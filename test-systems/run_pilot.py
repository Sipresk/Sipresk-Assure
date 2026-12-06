"""Drive the three test systems through weeks 7 to 10 against a running platform.

  python run_pilot.py --api http://localhost:8000 --weeks 7 8 9 10

Uses the demo connector keys created by the seed (dev only).
"""
from __future__ import annotations

import argparse
import json

import system_a_ticket_classifier as A
import system_b_knowledge_assistant as B
import system_c_eligibility as C

from aigov_connector import Connector


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--weeks", nargs="+", type=int, default=[7, 8, 9, 10])
    a = ap.parse_args()
    conns = {k: Connector(a.api, k, f"dev-connector-{k.lower()}") for k in ("SYS-A", "SYS-B", "SYS-C")}
    for w in a.weeks:
        out = {"week": w, "SYS-A": A.report(conns["SYS-A"], w), "SYS-B": B.report(conns["SYS-B"], w),
               "SYS-C": C.report(conns["SYS-C"], w)}
        print(json.dumps(out, default=lambda x: round(float(x), 3)))


if __name__ == "__main__":
    main()
