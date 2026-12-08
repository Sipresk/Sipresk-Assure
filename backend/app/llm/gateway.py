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

PROMPT_VERSIONS = {"extract_requirement": "extract-v4", "judge_evidence": "judge-v5"}

EXTRACT_SYSTEM = (
    "You turn one clause of a Government of Canada policy into a structured requirement. "
    "Answer with JSON only, using keys: obligation (one plain sentence), min_level (integer 1-4: the lowest "
    "AIA impact level where the clause applies; if the clause or its Appendix C text sets no level, use 1; "
    "if Appendix C says 'None' for a level, the clause does not apply at that level), genai_only (true only if "
    "the clause is limited to generative AI), languages (list of 'en'/'fr' only if the clause requires "
    "specific languages, else []), threshold (a number only if the clause states one, else null), "
    "evidence_type (document, metric or none). Use only the clause text."
)
JUDGE_SYSTEM = (
    "You check whether evidence shows that a control is in place. Use only the evidence text. "
    "Read every point in the rubric. A point is shown only if the evidence states it as done; a sentence "
    "saying it is not done, not recorded or missing does not show it. "
    "Answer with JSON only, using keys: verdict ('met' if every point is shown, 'partial' if some are, "
    "'notmet' if the evidence says the control is not in place, 'unable' if the evidence does not address it), "
    "reason (one sentence), missing (list of points not shown). Personal data has been replaced by tokens "
    "like [PERSON_ab12]; keep tokens exactly as they are."
)
VERDICTS = {"met": "met", "partial": "partial", "partially met": "partial", "notmet": "notmet", "not met": "notmet",
            "not_met": "notmet", "unable": "unable", "unable to determine": "unable"}


_CACHE: dict[tuple, list[dict]] = {}  # same question, same model and prompt -> reuse the samples
_CACHE_MAX = 5000


class LLMUnavailable(Exception):
    """The model endpoint did not give a usable answer."""


def normalize(task: str, v: dict) -> dict:
    """Make model output comparable across samples (case, types, synonyms)."""
    v = dict(v or {})
    if task == "judge_evidence":
        v["verdict"] = VERDICTS.get(str(v.get("verdict", "")).strip().lower(), "unable")
        v["missing"] = [str(x) for x in (v.get("missing") or [])] if isinstance(v.get("missing"), list) else []
    else:
        try:
            v["min_level"] = max(1, min(4, int(str(v.get("min_level", 1)).strip().upper().replace("LEVEL", "").strip()
                                               .replace("IV", "4").replace("III", "3").replace("II", "2").replace("I", "1"))))
        except ValueError:
            v["min_level"] = 1
        langs = v.get("languages") or []
        v["languages"] = sorted({str(x).lower()[:2] for x in langs if str(x).lower()[:2] in ("en", "fr")}) if isinstance(langs, list) else []
        v["genai_only"] = v.get("genai_only") in (True, "true", "True", 1)
        try:
            v["threshold"] = float(v["threshold"]) if v.get("threshold") not in (None, "", "null") else None
        except (TypeError, ValueError):
            v["threshold"] = None
    return v


@dataclass
class LLMAnswer:
    value: dict
    confidence: float
    samples: list[dict]
    model: str
    prompt_version: str
    privacy_summary: str


class LLMGateway:
    def __init__(self, guard: PrivacyGuard, settings=None, client: httpx.Client | None = None,
                 model: str | None = None, base_url: str | None = None):
        self.s = settings or get_settings()
        self.guard = guard
        self.client = client  # tests pass an httpx.Client with a mock transport
        self.api_key, self.json_mode = self.s.llm_api_key, True
        if model is None:
            from . import models
            info = models.active_info(self.s)
            model, base_url = info["model"], info["base_url"]
            self.api_key, self.json_mode = info["api_key"] or self.s.llm_api_key, info["json_mode"]
        self.model, self.base_url = model, base_url or self.s.llm_base_url

    # ---- public tasks -------------------------------------------------
    def extract_requirement(self, clause_text: str) -> LLMAnswer:
        return self._ask("extract_requirement", EXTRACT_SYSTEM, clause_text, key_fields=("min_level", "languages", "threshold", "genai_only"))

    def judge_evidence(self, rubric: str, evidence_text: str) -> LLMAnswer:
        body = f"CONTROL RUBRIC:\n{rubric}\n\nEVIDENCE:\n{evidence_text}"
        return self._ask("judge_evidence", JUDGE_SYSTEM, body, key_fields=("verdict",))

    # ---- core ---------------------------------------------------------
    def _ask(self, task: str, system: str, user_text: str, key_fields: tuple[str, ...]) -> LLMAnswer:
        clean = self.guard.sanitize(user_text)  # raises PrivacyBlocked if the text must not leave
        samples, errors = [], []
        ck = (self.s.llm_mode, self.base_url, self.model, PROMPT_VERSIONS[task], self.s.llm_samples, clean.text)
        cached = _CACHE.get(ck) if self.s.llm_mode != "mock" else None
        for i in range(0 if cached else max(1, self.s.llm_samples)):
            if self.s.llm_mode == "mock":
                samples.append(normalize(task, self._mock(task, clean.text)))
                continue
            try:
                samples.append(normalize(task, self._remote(system, clean.text, i)))
            except (httpx.HTTPError, ValueError, KeyError) as e:
                errors.append(str(e)[:200])
        if cached:
            samples = cached
        elif samples and self.s.llm_mode != "mock":
            if len(_CACHE) >= _CACHE_MAX:
                _CACHE.clear()
            _CACHE[ck] = samples
        if not samples:
            raise LLMUnavailable(f"No usable answer from {self.model}: {errors[-1] if errors else 'unknown error'}")
        keys = [json.dumps({k: s.get(k) for k in key_fields}, sort_keys=True) for s in samples]
        top, n = Counter(keys).most_common(1)[0]
        chosen = next(s for s, k in zip(samples, keys) if k == top)
        restored = json.loads(clean.restore(json.dumps(chosen, ensure_ascii=False)))
        return LLMAnswer(
            value=restored,
            confidence=round(n / len(samples), 2),
            samples=samples,
            model="mock-rules-1" if self.s.llm_mode == "mock" else self.model,
            prompt_version=PROMPT_VERSIONS[task],
            privacy_summary=clean.summary(),
        )

    def _remote(self, system: str, text: str, i: int) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
            "temperature": 0.0 if i == 0 else self.s.llm_temperature,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        last: Exception | None = None
        for _ in range(1 + max(0, self.s.llm_retries)):
            try:
                post = self.client.post if self.client else httpx.post
                r = post(url, json=payload, headers=headers, timeout=self.s.llm_timeout_s)
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"] or ""
                content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)  # reasoning models
                m = re.search(r"\{.*\}", content, re.DOTALL)
                if not m:
                    raise ValueError("no JSON object in the answer")
                return json.loads(m.group(0))
            except (httpx.HTTPError, ValueError, KeyError) as e:
                last = e
        raise last or ValueError("no answer")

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
