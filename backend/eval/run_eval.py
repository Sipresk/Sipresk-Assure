"""TRL 5 evaluation harness. Runs the full pilot script in-process and scores it against gold.yaml.

  python -m eval.run_eval            # mock LLM
  AIGOV_LLM_MODE=remote AIGOV_LLM_BASE_URL=http://gpu:8001/v1 python -m eval.run_eval

Writes eval/report.md and prints a JSON summary. Targets come from the pilot plan.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "test-systems"))

from app import db as dbmod  # noqa: E402
from app.seed import seed  # noqa: E402

TARGETS = {"rule_to_control_agreement": 0.85, "impact_recall": 0.95, "impact_precision": 0.80,
           "planted_gaps_detected": 1.0, "trace_complete": 1.0, "high_conf_correct": 0.90}
H = lambda u: {"X-User": u}  # noqa: E731


def main() -> dict:
    gold = yaml.safe_load((Path(__file__).parent / "gold.yaml").read_text())
    tmp = tempfile.mkdtemp()
    dbmod.init_engine(f"sqlite:///{tmp}/eval.db")
    seed(reset=True)
    from app.main import app
    c = TestClient(app)
    res, notes = {}, []

    def state(sysk, ctl):
        return next((f for f in c.get(f"/findings?system={sysk}", headers=H("auditor")).json() if f["control"] == ctl), None)

    def check(step):
        ok = 0
        for s, ctl, want in gold["planted_gaps"][step]:
            f = state(s, ctl)
            got = f["state"] if f else "missing"
            ok += got == want
            if got != want:
                notes.append(f"{step}: {s} {ctl} expected {want}, got {got}")
        return ok, len(gold["planted_gaps"][step])

    # 1. rule-to-control agreement on v2 (already ingested by seed) and v3
    reqs = {r["clause"]: r for r in c.get("/requirements", headers=H("admin")).json() if r["framework"] == "DADM" and r["version"] == 1}
    t0 = time.time()
    v3 = c.post("/intake/sources", headers=H("admin"),
                json={"framework": "DADM", "version": "v3", "text": (ROOT / "seed/policies/dadm_v3.md").read_text()}).json()
    intake_seconds = time.time() - t0
    drafts = {d["clause"]: d for d in v3["drafts"] if d["change"] != "retired"}
    agree = total = 0
    for ver, items in gold["requirements"].items():
        for clause, exp in items.items():
            got = reqs.get(clause) if ver == "v2" else drafts.get(clause)
            if not got:
                notes.append(f"{ver} clause {clause}: no draft")
                total += 4
                continue
            crit = got["criteria"]
            pairs = [(got["min_level"], exp["min_level"]), (sorted(crit.get("languages", [])), sorted(exp["languages"])),
                     (crit.get("threshold"), exp["threshold"]), (got["genai_only"], exp["genai_only"])]
            for g, e in pairs:
                total += 1
                agree += g == e
                if g != e:
                    notes.append(f"{ver} clause {clause}: got {g}, expected {e}")
    res["rule_to_control_agreement"] = agree / total

    # 2. initial planted gap
    ok0, n0 = check("initial")

    # 3. approve v3, impact recall/precision, reassess
    t0 = time.time()
    ap = c.post(f"/intake/sources/{v3['source_version_id']}/approve", headers=H("admin"), json={}).json()
    found = {(p["system"], p["control"]) for p in ap["impact"]["paths"]}
    want = {tuple(x) for x in gold["impact_v3"]}
    res["impact_recall"] = len(found & want) / len(want)
    res["impact_precision"] = len(found & want) / max(1, len(found))
    for miss in sorted(want - found):
        notes.append(f"impact missed {miss}")
    for extra in sorted(found - want):
        notes.append(f"impact extra {extra}")
    c.post(f"/impact/{ap['impact_run_id']}/reassess", headers=H("reviewer"))
    res["rule_change_to_reassessed_seconds"] = round(time.time() - t0 + intake_seconds, 2)
    ok1, n1 = check("after_v3")

    # 4. weeks 7-10 from the real test systems
    import system_a_ticket_classifier as A
    import system_b_knowledge_assistant as B
    import system_c_eligibility as C

    class InProc:
        def __init__(self, key):
            self.key, self.h = key, {"X-Connector-Key": f"dev-connector-{key.lower()}"}

        def send_metric(self, kind, name, period, value, model_version=""):
            return c.post(f"/ingest/{self.key}/metrics", headers=self.h, json={"kind": kind, "name": name, "period": period,
                                                                                "value": float(value), "model_version": model_version}).json()

        def send_event(self, type_, **data):
            return c.post(f"/ingest/{self.key}/events", headers=self.h, json={"type": type_, "data": data}).json()

    conns = {k: InProc(k) for k in ("SYS-A", "SYS-B", "SYS-C")}
    oks = []
    for w in (7, 8, 9, 10):
        t0 = time.time()
        A.report(conns["SYS-A"], w)
        B.report(conns["SYS-B"], w)
        C.report(conns["SYS-C"], w)
        if w == 7:
            res["metric_to_ticket_seconds"] = round(time.time() - t0, 2)
        if f"week_{w}" in gold["planted_gaps"]:
            oks.append(check(f"week_{w}"))
    ok = ok0 + ok1 + sum(o for o, _ in oks)
    n = n0 + n1 + sum(m for _, m in oks)
    res["planted_gaps_detected"] = ok / n

    # 5. trace completeness and high-confidence correctness
    fs = c.get("/findings", headers=H("auditor")).json()
    complete = 0
    for f in fs:
        t = c.get(f"/findings/{f['key']}/trace", headers=H("auditor")).json()
        has = t["requirement"]["key"] and t["control"]["key"] and t["policy_source"]["framework"] and t["history"]
        if t["control"]["type"] == "doc" and f["state"] not in ("na",) and f["evidence"]:
            has = has and len(t["evidence"]) == len(f["evidence"])
        if t["control"]["type"] == "metric" and f["state"] in ("met", "notmet"):
            has = has and bool(t["finding"]["metric"])
        complete += bool(has)
    res["trace_complete"] = complete / len(fs)
    final_gold = {(s, ctl): st for s, ctl, st in gold["planted_gaps"]["week_10"]}
    hc = [f for f in fs if f["confidence"] >= 0.8 and (f["system"], f["control"]) in final_gold]
    res["high_conf_correct"] = (sum(f["state"] == final_gold[(f["system"], f["control"])] for f in hc) / len(hc)) if hc else 1.0
    res["audit_chain_intact"] = c.get("/audit/verify", headers=H("auditor")).json()["intact"]
    res["tickets"] = [{k: t[k] for k in ("key", "system", "title", "status")} for t in c.get("/tickets", headers=H("owner")).json()]

    passed = {k: res[k] >= v for k, v in TARGETS.items()}
    lines = ["# TRL 5 evaluation report", "", f"LLM mode: `{__import__('app.config', fromlist=['x']).get_settings().llm_mode}`", "",
             "| Measure | Result | Target | Pass |", "|---|---|---|---|"]
    for k, v in TARGETS.items():
        lines.append(f"| {k.replace('_', ' ')} | {res[k]:.2f} | {v:.2f} | {'yes' if passed[k] else 'NO'} |")
    lines += ["", f"Rule change to full reassessment: {res['rule_change_to_reassessed_seconds']} s (target: under 1 day)",
              f"Metric breach to ticket: {res['metric_to_ticket_seconds']} s (target: under 1 hour)",
              f"Audit chain intact: {res['audit_chain_intact']}", "", "## Tickets", ""]
    lines += [f"- {t['key']} {t['system']}: {t['title']} ({t['status']})" for t in res["tickets"]]
    lines += ["", "## Notes", ""] + ([f"- {n}" for n in notes] or ["- none"])
    (Path(__file__).parent / "report.md").write_text("\n".join(lines) + "\n")
    summary = {**{k: round(v, 3) if isinstance(v, float) else v for k, v in res.items() if k != "tickets"}, "all_targets_met": all(passed.values())}
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    out = main()
    sys.exit(0 if out["all_targets_met"] else 1)
