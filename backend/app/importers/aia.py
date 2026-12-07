"""Read results exported by the official Algorithmic Impact Assessment tool (github.com/canada-ca/aia-eia-js).

An export ("version": "v0.10.0", "data": {...}) stores each answer as a code such as "item1-2"
(first choice, worth 2 points). The impact level is not in the export; the tool computes it on
screen. This module recomputes it with the same rules as the tool (src/store.ts,
calculateFinalScore), using the questionnaire of the matching tool version (seed/aia-survey).

answers_to_evidence() turns the yes/no answers that match DADM controls into short evidence
statements, each pointing to its question. Questions are found by their wording, not their
internal name, because names changed between tool versions.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

SURVEY_DIR = Path(__file__).resolve().parents[2] / "seed" / "aia-survey"
VERSIONS = ("v0.9", "v0.9.1", "v0.10.0", "v1.0.0", "v1.0.1")
SELECT = ("radiogroup", "checkbox", "dropdown")

# (control, short label, words that must all be in the question, sentence if Yes, sentence if No)
RULES = [
    ("CTL-DOCUMENT", "audit trail records all decisions", ["audit trail", "recommendations or decisions"],
     "The audit trail records all recommendations or decisions made by the system.",
     "The audit trail does not record all recommendations or decisions made by the system."),
    ("CTL-DOCUMENT", "system version per decision", ["version of the system was used"],
     "The audit trail identifies the system version used for each decision.",
     "The audit trail does not identify the system version used for each decision."),
    ("CTL-DOCUMENT", "log of changes to model and system", ["log", "changes made to the"],
     "A change log records all changes made to the model and the system.",
     "There is no change log of the changes made to the model and the system."),
    ("CTL-DOCUMENT", "change control", ["change control"],
     "Change control records changes to how the system operates or performs.",
     "Change control does not record changes to how the system operates or performs."),
    ("CTL-FEEDBACK", "user feedback", ["feedback by users"],
     "A mechanism captures feedback from users of the system.",
     "There is no mechanism to capture feedback from users of the system."),
    ("CTL-FEEDBACK", "human override", ["human override"],
     "Officers can override the decisions of the system.", "Officers cannot override the decisions of the system."),
    ("CTL-FEEDBACK", "overrides logged", ["log the instances when overrides"],
     "Each override is logged.", "Overrides are not logged."),
    ("CTL-RECOURSE", "recourse process", ["recourse process"],
     "A recourse process lets clients challenge the decision.",
     "There is no recourse process for clients to challenge the decision."),
    ("CTL-BIAS-TEST", "bias testing of datasets", ["test datasets against biases"],
     "Datasets are tested for bias and other unexpected outcomes using documented processes.",
     "There are no documented processes to test datasets for bias."),
    ("CTL-DATAQ", "data quality issues documented", ["data quality issues"],
     "Data quality issues found during design are documented with how they were resolved.",
     "Data quality issues found during design are not documented."),
    ("CTL-DATAQ", "outdated or unreliable data", ["outdated or unreliable data"],
     "A documented process manages the risk that outdated or unreliable data is used.",
     "There is no documented process to manage outdated or unreliable data."),
    ("CTL-GBA", "GBA Plus of the data", ["analysis plus", "of the data"],
     "A Gender-based Analysis Plus of the data was done.", "No Gender-based Analysis Plus of the data was done."),
    ("CTL-DATA-GOV", "Privacy Impact Assessment", ["have you undertaken a p"],
     "A Privacy Impact Assessment was done or updated for the system.",
     "No Privacy Impact Assessment was done or updated for this system."),
    ("CTL-DATA-GOV", "access permissions", ["revoke access permission"],
     "A process grants, monitors and revokes access to the system.",
     "There is no process to grant, monitor and revoke access to the system."),
]


def load(path: str | Path) -> dict:
    raw = Path(path).read_bytes()
    d = json.loads(raw)
    if "data" not in d or "version" not in d:
        raise ValueError("Not an AIA tool export: expected 'version' and 'data'.")
    d["_sha256"] = hashlib.sha256(raw).hexdigest()
    return d


def _norm(version: str) -> str:
    v = version if version.startswith("v") else f"v{version}"
    if v in VERSIONS:
        return v
    older = [x for x in VERSIONS if x <= v]  # simple string order is fine for these five
    return older[-1] if older else VERSIONS[0]


@lru_cache
def survey(version: str) -> dict:
    """{question name: (question, parent panel name)} for a tool version."""
    s = json.loads((SURVEY_DIR / _norm(version) / "survey-enfr.json").read_text(encoding="utf-8"))
    out: dict[str, tuple[dict, str]] = {}

    def walk(els, parent):
        for e in els:
            if e.get("type") == "panel":
                walk(e.get("elements", []), e.get("name", ""))
            elif "name" in e:
                out[e["name"]] = (e, parent)
    for p in s["pages"]:
        walk(p.get("elements", []), p.get("name", ""))
    return out


def _val(v) -> float:
    if isinstance(v, list):
        return sum(_val(x) for x in v)
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str) and "-" in v:
        try:
            return float(v[v.rfind("-") + 1:])
        except ValueError:
            return 0
    return 0


def _kind(name: str) -> int:  # store.ts getScoreTypeHelper: 2 raw, 3 mitigation, 1 none
    return 2 if name.endswith("-RS") else 3 if name.endswith("-MS") else 1 if name.endswith("-NS") else 0


def score(data: dict, version: str) -> dict:
    """Raw impact score, mitigation score, final score and impact level, as the tool computes them."""
    raw = max_raw = mit = max_mit = 0.0
    for name, (q, parent) in survey(version).items():
        if q.get("type") not in SELECT:
            continue
        k = _kind(name) or _kind(parent) or 1
        vals = [_val(c["value"] if isinstance(c, dict) else c) for c in q.get("choices", [])]
        mx = (max(vals) if vals else 0) if q["type"] != "checkbox" else sum(vals)
        if k == 2:
            raw, max_raw = raw + _val(data.get(name)), max_raw + mx
        elif k == 3:
            mit, max_mit = mit + _val(data.get(name)), max_mit + mx
    total = round((1 - 0.15) * raw) if mit >= 0.8 * (max_mit / 2) else raw
    level = 1 if total <= max_raw * 0.25 else 2 if total <= max_raw * 0.5 else 3 if total <= max_raw * 0.75 else 4
    return {"raw": int(raw), "mitigation": int(mit), "total": int(total), "level": level, "max_raw": int(max_raw),
            "tool_version": _norm(version)}


def _title(q: dict) -> str:
    t = q.get("title", "")
    return (t.get("default", "") if isinstance(t, dict) else t) or ""


def _choice_text(q: dict, code) -> str | None:
    for c in q.get("choices", []):
        if isinstance(c, dict) and c.get("value") == code:
            t = c.get("text", "")
            return (t.get("default", "") if isinstance(t, dict) else t).strip()
    return None


def _find(version: str, words: list[str]) -> tuple[str, dict] | None:
    hits = [(n, q) for n, (q, _) in survey(version).items()
            if q.get("type") in SELECT and all(w in _title(q).lower() for w in words)]
    hits.sort(key=lambda h: (0 if "Implementation" in h[0] else 1, h[0]))  # implementation phase first
    return hits[0] if hits else None


def answers_to_evidence(data: dict, version: str) -> list[dict]:
    out = []
    for ctl, label, words, yes, no in RULES:
        hit = _find(version, words)
        if not hit:
            continue
        name, q = hit
        text = _choice_text(q, data.get(name))
        if text not in ("Yes", "No"):
            continue  # unanswered or "Not applicable"
        out.append({"control": ctl, "field": name, "question": _title(q).strip(), "label": label,
                    "answer": text, "text": yes if text == "Yes" else no})
    return out


def summary(d: dict) -> dict:
    a, fr = d["data"], d.get("translationsOnResult", {})
    pid = a.get("projectDetailsID", "")
    return {"tool_version": d.get("version", ""), "title_en": a.get("projectDetailsTitle", "").strip(),
            "title_fr": fr.get("projectDetailsTitle", "").strip(), "project_id": "" if pid in ("N/A", "S.O.") else pid,
            "branch": a.get("projectDetailsBranch", "").strip(), "program": a.get("projectDetailsProgram", "").strip(),
            "decision": (a.get("decisionSector3") or "").replace("**", "").strip(), "pib": a.get("aboutDataSource12", ""),
            "description": (a.get("projectDetailsDescription") or "").strip().strip('"').strip()}
