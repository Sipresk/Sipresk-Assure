"""Read results exported by the official Algorithmic Impact Assessment tool (github.com/canada-ca/aia-eia-js).

The export ("version": "v0.10.0", "data": {...}) stores each answer as a code such as "item1-2"
(first choice, worth 2 points) or "item2-0" (second choice, no points). For yes/no questions the
first choice is Yes. Free-text answers are stored as text. The impact level is NOT in the export:
the tool computes it on screen, and it appears in the results PDF. It must be given separately.

answers_to_evidence() turns the yes/no mitigation answers that map to DADM controls into short
evidence statements, each pointing back to the question it came from.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

# (field, control, question label in the results PDF, sentence if Yes, sentence if No)
RULES = [
    ("fairnessImplementation2", "CTL-DOCUMENT", "Procedural fairness: audit trail records all recommendations or decisions",
     "The audit trail records all recommendations or decisions made by the system.",
     "The audit trail does not record all recommendations or decisions made by the system."),
    ("fairnessImplementation8", "CTL-DOCUMENT", "Procedural fairness: audit trail identifies the system version for each decision",
     "The audit trail identifies the system version used for each decision.",
     "The audit trail does not identify the system version used for each decision."),
    ("fairnessImplementation5", "CTL-DOCUMENT", "Procedural fairness: log of all changes to the model and system",
     "A change log records all changes made to the model and the system.",
     "There is no change log of the changes made to the model and the system."),
    ("fairnessImplementation16", "CTL-DOCUMENT", "Procedural fairness: change control records changes to operation or performance",
     "Change control records changes to how the system operates or performs.",
     "Change control does not record changes to how the system operates or performs."),
    ("fairnessImplementation12", "CTL-FEEDBACK", "Procedural fairness: mechanism to capture user feedback",
     "A mechanism captures feedback from users of the system.",
     "There is no mechanism to capture feedback from users of the system."),
    ("fairnessImplementation14", "CTL-FEEDBACK", "Procedural fairness: human override of system decisions",
     "Officers can override the decisions of the system.",
     "Officers cannot override the decisions of the system."),
    ("fairnessImplementation15", "CTL-FEEDBACK", "Procedural fairness: overrides are logged",
     "Each override is logged.", "Overrides are not logged."),
    ("fairnessImplementation13", "CTL-RECOURSE", "Procedural fairness: recourse process for clients",
     "A recourse process lets clients challenge the decision.",
     "There is no recourse process for clients to challenge the decision."),
    ("dataQualityImplementation1", "CTL-BIAS-TEST", "Data quality: documented processes to test datasets for bias",
     "Datasets are tested for bias and other unexpected outcomes using documented processes.",
     "There are no documented processes to test datasets for bias."),
    ("dataQualityImplementation3", "CTL-DATAQ", "Data quality: process to document how data quality issues were resolved",
     "Data quality issues found during design are documented with how they were resolved.",
     "Data quality issues found during design are not documented."),
    ("dataQualityImplementation8", "CTL-DATAQ", "Data quality: process to manage the risk of outdated or unreliable data",
     "A documented process manages the risk that outdated or unreliable data is used.",
     "There is no documented process to manage outdated or unreliable data."),
    ("dataQualityImplementation5", "CTL-GBA", "Data quality: Gender-based Analysis Plus of the data",
     "A Gender-based Analysis Plus of the data was done.",
     "No Gender-based Analysis Plus of the data was done."),
    ("privacyImplementation1", "CTL-DATA-GOV", "Privacy: Privacy Impact Assessment done or updated",
     "A Privacy Impact Assessment was done or updated for the system.",
     "No Privacy Impact Assessment was done or updated for this system."),
    ("fairnessImplementation11", "CTL-DATA-GOV", "Procedural fairness: process to grant, monitor and revoke access",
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


def answer(code) -> bool | None:
    """True for Yes, False for No, None when unanswered or not a yes/no code."""
    if not isinstance(code, str) or not code.startswith("item"):
        return None
    return code.startswith("item1")


def summary(d: dict) -> dict:
    a, fr = d["data"], d.get("translationsOnResult", {})
    pid = a.get("projectDetailsID", "")
    return {"tool_version": d.get("version", ""), "title_en": a.get("projectDetailsTitle", "").strip(),
            "title_fr": fr.get("projectDetailsTitle", "").strip(), "project_id": "" if pid in ("N/A", "S.O.") else pid,
            "branch": a.get("projectDetailsBranch", "").strip(), "program": a.get("projectDetailsProgram", "").strip(),
            "decision": (a.get("decisionSector3") or "").replace("**", "").strip(), "pib": a.get("aboutDataSource12", ""),
            "description": (a.get("projectDetailsDescription") or "").strip().strip('"').strip()}


def answers_to_evidence(d: dict) -> list[dict]:
    a = d["data"]
    out = []
    for field, ctl, label, yes, no in RULES:
        v = answer(a.get(field))
        if v is None:
            continue
        out.append({"control": ctl, "field": field, "question": label, "answer": "Yes" if v else "No",
                    "text": yes if v else no})
    return out
