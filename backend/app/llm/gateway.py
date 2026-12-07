"""LLM gateway. Every model call in the platform goes through here.

- Talks to any OpenAI-compatible endpoint (for example vLLM serving an open-weight model in Canada).
- Runs every prompt through the privacy guard first; the model only ever sees tokens.
- Asks the same question several times; agreement across runs becomes the confidence score.
- Has an offline mock with deterministic rules, so tests and demos run without a GPU.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass

import httpx

from ..config import get_settings
from ..privacy import PrivacyGuard

PROMPT_VERSIONS = {"extract_requirement": "extract-v3", "judge_evidence": "judge-v4"}

EXTRACT_SYSTEM = (
    "You turn one clause of a Government of Canada policy into a structured requirement. "
    "Answer with JSON only, using keys: obligation (one plain sentence), min_level (1-4, the lowest "
    "AIA impact level where the clause applies), genai_only (true/false), languages (list of 'en'/'fr' "
    "if the clause requires specific languages, else []), threshold (number or null), evidence_type "
    "(document, metric or none). Cite nothing outside the clause."
)
JUDGE_SYSTEM = (
    "You check whether evidence shows that a control is in place. Use only the evidence text. "
    "Answer with JSON only, using keys: verdict (met, partial, notmet, unable), reason (one sentence), "
    "missing (list of what is missing). Personal data has been replaced by tokens like [PERSON_ab12]; "
    "keep tokens exactly as they are."
)


@dataclass
class LLMAnswer:
    value: dict
    confidence: float
    samples: list[dict]
    model: str
    prompt_version: str
    privacy_summary: str


class LLMGateway:
    def __init__(self, guard: PrivacyGuard, settings=None):
        self.s = settings or get_settings()
        self.guard = guard

    # ---- public tasks -------------------------------------------------
    def extract_requirement(self, clause_text: str) -> LLMAnswer:
        return self._ask("extract_requirement", EXTRACT_SYSTEM, clause_text, key_fields=("min_level", "languages", "threshold", "genai_only"))

    def judge_evidence(self, rubric: str, evidence_text: str) -> LLMAnswer:
        body = f"CONTROL RUBRIC:\n{rubric}\n\nEVIDENCE:\n{evidence_text}"
        return self._ask("judge_evidence", JUDGE_SYSTEM, body, key_fields=("verdict",))

    # ---- core ---------------------------------------------------------
    def _ask(self, task: str, system: str, user_text: str, key_fields: tuple[str, ...]) -> LLMAnswer:
        clean = self.guard.sanitize(user_text)  # raises PrivacyBlocked if the text must not leave
        samples = []
        for i in range(max(1, self.s.llm_samples)):
            raw = self._mock(task, clean.text) if self.s.llm_mode == "mock" else self._remote(system, clean.text, i)
            samples.append(raw)
        keys = [json.dumps({k: s.get(k) for k in key_fields}, sort_keys=True) for s in samples]
        top, n = Counter(keys).most_common(1)[0]
        chosen = next(s for s, k in zip(samples, keys) if k == top)
        restored = json.loads(clean.restore(json.dumps(chosen, ensure_ascii=False)))
        return LLMAnswer(
            value=restored,
            confidence=round(n / len(samples), 2),
            samples=samples,
            model="mock-rules-1" if self.s.llm_mode == "mock" else self.s.llm_model,
            prompt_version=PROMPT_VERSIONS[task],
            privacy_summary=clean.summary(),
        )

    def _remote(self, system: str, text: str, i: int) -> dict:
        payload = {
            "model": self.s.llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
            "temperature": 0.0 if i == 0 else 0.7,
            "response_format": {"type": "json_object"},
        }
        r = httpx.post(f"{self.s.llm_base_url.rstrip('/')}/chat/completions", json=payload,
                       headers={"Authorization": f"Bearer {self.s.llm_api_key}"}, timeout=self.s.llm_timeout_s)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", content, re.DOTALL)
        return json.loads(m.group(0)) if m else {}

    # ---- offline mock (deterministic rules over the sanitized text) ----
    def _mock(self, task: str, text: str) -> dict:
        t = text.lower()
        if task == "extract_requirement":
            lvl = 1
            m = re.search(r"level\s+(iv|iii|ii|i|[1-4])\b", t)
            if m:
                lvl = {"i": 1, "ii": 2, "iii": 3, "iv": 4}.get(m.group(1), None) or int(m.group(1))
            langs = ["en", "fr"] if ("english and french" in t or "both official languages" in t) else (["en"] if "english" in t else [])
            th = re.search(r"(?:at least|not below|minimum of)\s+(0\.\d+)", t)
            parts = re.split(r"(?<=[.!?])\s", text.strip())
            sentence = next((x for x in parts if len(x.split()) >= 6), parts[0])  # skip a short heading
            return {
                "obligation": sentence[:240],
                "min_level": lvl,
                "genai_only": "generative" in t,
                "languages": langs,
                "threshold": float(th.group(1)) if th else None,
                "evidence_type": "metric" if th else "document",
            }
        # judge_evidence
        rub, _, ev = text.partition("EVIDENCE:")
        ev_l = ev.lower()
        if len(ev_l.strip()) < 20:
            return {"verdict": "unable", "reason": "The evidence text is too short to judge.", "missing": ["evidence text"]}
        needs = [w for w in re.findall(r"must (?:mention|include|show) ([a-z /,\-]+)", rub.lower()) for w in re.split(r",| and ", w)]
        needs = [n.strip() for n in needs if n.strip()]
        sentences = [x for x in re.split(r"(?<=[.!?;])\s+|\n+", ev_l) if x.strip()]
        neg = re.compile(r"\b(not|no|never|without|none|cannot)\b|n't")

        def shown(need: str) -> bool:  # "a/b" means a or b; a point stated only in negative sentences is missing
            return any(alt.strip() in x and not neg.search(x) for alt in need.split("/") for x in sentences)

        missing = [n for n in needs if not shown(n)]
        if needs and not missing:
            return {"verdict": "met", "reason": "The evidence covers every point in the rubric.", "missing": []}
        if needs and len(missing) < len(needs):
            return {"verdict": "partial", "reason": "The evidence covers some points in the rubric.", "missing": missing}
        return {"verdict": "unable", "reason": "The evidence does not clearly show the control in place.", "missing": missing or ["clear statement"]}
