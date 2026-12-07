"""Quick check that a real model answers the platform's two tasks well, before the full evaluation.

  AIGOV_LLM_MODE=remote AIGOV_LLM_BASE_URL=http://localhost:8001/v1 AIGOV_LLM_MODEL=... python -m eval.check_llm

Exits 1 if the endpoint fails or more than one answer is wrong.
"""
from __future__ import annotations

import sys
import time

from app import official
from app.config import get_settings
from app.llm import LLMUnavailable
from app.services.engine import gateway_for
from app.services.intake import parse_clauses

CASES_EXTRACT = [("6.3.7", 2), ("6.3.13", 3), ("6.2.1", 1), ("6.3.8", 2)]  # (2025 clause, expected lowest level)
CASES_JUDGE = [
    ("The evidence must mention audit trail, system version and change log/change control.",
     "The audit trail records all recommendations or decisions made by the system. The audit trail does not identify "
     "the system version used for each decision. There is no change log of the changes made to the model and the system.",
     {"partial", "notmet"}),
    ("The evidence must mention independent, peer review and findings.",
     "The peer review was done by the Data Science Division at ESDC, which is independent of CBSA. The findings list "
     "zero major issues and one minor issue. CBSA published the review and its response.", {"met"}),
    ("The evidence must mention legal services.", "The team held a weekly stand-up about the user interface.", {"unable", "notmet"}),
]


def main() -> int:
    s = get_settings()
    from app.llm.models import active
    model, url = active(s)
    print(f"Model {model} at {url} (mode {s.llm_mode}, Appendix C as {s.dadm_appendix})")
    gw = gateway_for("check")
    clauses = parse_clauses(official.dadm("2025")["text"])
    wrong = 0
    try:
        for c, want in CASES_EXTRACT:
            t0 = time.time()
            a = gw.extract_requirement(clauses[c])
            ok = a.value["min_level"] == want
            wrong += not ok
            print(f"{'ok ' if ok else 'BAD'} extract {c}: level {a.value['min_level']} (want {want}), "
                  f"agreement {a.confidence}, {time.time() - t0:.1f}s")
        for rubric, ev, want in CASES_JUDGE:
            t0 = time.time()
            a = gw.judge_evidence(rubric, ev)
            ok = a.value["verdict"] in want
            wrong += not ok
            print(f"{'ok ' if ok else 'BAD'} judge: {a.value['verdict']} (want {'/'.join(sorted(want))}), "
                  f"agreement {a.confidence}, {time.time() - t0:.1f}s; reason: {a.value.get('reason', '')[:100]}")
    except LLMUnavailable as e:
        print(f"Endpoint problem: {e}")
        return 1
    print(f"{wrong} wrong of {len(CASES_EXTRACT) + len(CASES_JUDGE)}")
    return 1 if wrong > 1 else 0


if __name__ == "__main__":
    sys.exit(main())
