"""TRL 5 evaluation harness. Runs the pilot script in-process and scores it against gold.yaml.

The policy change is the real one: DADM 2019 (archived) to the June 2025 amendment, from the TBS XML.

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
REAL = {"SYS-IRCC-WP", "SYS-CBSA-CRES"}


def main() -> dict:
    gold = yaml.safe_load((Path(__file__).parent / "gold.yaml").read_text())
    tmp = tempfile.mkdtemp()
    dbmod.init_engine(f"sqlite:///{tmp}/eval.db")
    seed(reset=True)
    from app.main import app
    c = TestClient(app)
    res, notes = {}, []

    auditor = lambda k: "goc-auditor" if k in REAL else "auditor"  # noqa: E731

    def state(sysk, ctl):
        return next((f for f in c.get(f"/findings?system={sysk}", headers=H(auditor(sysk))).json() if f["control"] == ctl), None)

    def check(step):
        ok = 0
        for s, ctl, want in gold["planted_gaps"][step]:
            f = state(s, ctl)
            got = f["state"] if f else "missing"
            ok += got in want.split("|")  # "partial|notmet": either one reports the gap
            if got not in want.split("|"):
                notes.append(f"{step}: {s} {ctl} expected {want}, got {got}")
        return ok, len(gold["planted_gaps"][step])

    # 1. rule-to-control agreement on 2019 (loaded by seed) and on the 2025 drafts
    reqs = {r["key"]: r for r in c.get("/requirements", headers=H("admin")).json() if r["framework"] == "DADM" and r["version"] == 1}
    t0 = time.time()
    v25 = c.post("/intake/sources", headers=H("admin"), json={"framework": "DADM", "version": "2025", "official": "2025"}).json()
    intake_seconds = time.time() - t0
    drafts = {d["key"]: d for d in v25["drafts"] if d["change"] != "retired"}
    agree = total = 0
    for ver, items in gold["requirements"].items():
        got_all = reqs if ver == "2019" else drafts
        for key, exp in items.items():
            got = got_all.get(key)
            if not got:
                notes.append(f"{ver} {key}: missing")
                total += 2
                continue
            for g, e in ((got["min_level"], exp["min_level"]), ((got["criteria"] or {}).get("threshold"), exp.get("threshold"))):
                total += 1
                agree += g == e
                if g != e:
                    notes.append(f"{ver} {key}: got {g}, expected {e}")
    res["rule_to_control_agreement"] = agree / total

    # 2. initial planted gaps
    ok0, n0 = check("initial")

    # 3. approve 2025; expected impact is computed from the gold levels, not from the platform's drafts
    t0 = time.time()
    ap = c.post(f"/intake/sources/{v25['source_version_id']}/approve", headers=H("admin"), json={}).json()
    ctl_of = {}
    for ctl in c.get("/controls", headers=H("admin")).json():
        ctl_of.setdefault(ctl["requirement"], []).append(ctl["key"])
    levels = {s["key"]: s["impact_level"] for u in ("auditor", "goc-auditor") for s in c.get("/systems", headers=H(u)).json()}
    g19, g25 = gold["requirements"]["2019"], gold["requirements"]["2025"]
    want = set()
    for key in set(g19) | set(g25):
        old, new = g19.get(key), g25.get(key)
        for ctl in ctl_of.get(key, []):
            for sk, lvl in levels.items():
                if (old and lvl >= old["min_level"]) or (new and lvl >= new["min_level"]):
                    want.add((sk, ctl))
    found = set()
    for tenant, user in (("ssc", "reviewer"), ("goc", "goc-reviewer")):
        run = next(r for r in c.get("/impact", headers=H(user)).json() if r["id"] == ap["impact_runs"][tenant])
        found |= {(p["system"], p["control"]) for p in run["report"]["paths"]}
        c.post(f"/impact/{run['id']}/reassess", headers=H(user))
    res["impact_recall"] = len(found & want) / len(want)
    res["impact_precision"] = len(found & want) / max(1, len(found))
    for miss in sorted(want - found):
        notes.append(f"impact missed {miss}")
    for extra in sorted(found - want):
        notes.append(f"impact extra {extra}")
    res["impact_pairs"] = len(found)
    res["rule_change_to_reassessed_seconds"] = round(time.time() - t0 + intake_seconds, 2)
    ok1, n1 = check("after_2025")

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
    fs = [(u, f) for u in ("auditor", "goc-auditor") for f in c.get("/findings", headers=H(u)).json()]
    complete = 0
    for u, f in fs:
        t = c.get(f"/findings/{f['key']}/trace", headers=H(u)).json()
        has = t["requirement"]["key"] and t["control"]["key"] and t["policy_source"]["framework"] and t["history"]
        if t["control"]["type"] == "doc" and f["state"] not in ("na",) and f["evidence"]:
            has = has and len(t["evidence"]) == len(f["evidence"])
        if t["control"]["type"] == "metric" and f["state"] in ("met", "notmet"):
            has = has and bool(t["finding"]["metric"])
        complete += bool(has)
    res["trace_complete"] = complete / len(fs)
    final_gold = {(s, ctl): st for s, ctl, st in gold["planted_gaps"]["week_10"]}
    fs = [f for _, f in fs]
    hc = [f for f in fs if f["confidence"] >= 0.8 and (f["system"], f["control"]) in final_gold]
    res["high_conf_correct"] = (sum(f["state"] == final_gold[(f["system"], f["control"])] for f in hc) / len(hc)) if hc else 1.0
    res["audit_chain_intact"] = c.get("/audit/verify", headers=H("auditor")).json()["intact"]
    res["tickets"] = [{k: t[k] for k in ("key", "system", "title", "status")} for t in c.get("/tickets", headers=H("owner")).json()]

    passed = {k: res[k] >= v for k, v in TARGETS.items()}
    st = __import__("app.config", fromlist=["x"]).get_settings()
    res["llm"] = {"mode": st.llm_mode, "model": __import__("app.llm.models", fromlist=["x"]).active(st)[0] if st.llm_mode != "mock" else "mock-rules-1",
                  "samples": st.llm_samples, "appendix_mode": st.dadm_appendix}
    lines = ["# TRL 5 evaluation report", "",
             "Policy change: official DADM 2019 text to the June 24, 2025 amendment (TBS XML).",
             "Systems: three test systems (SSC) and 39 real systems from published AIAs (11 departments).", "", f"LLM mode: `{__import__('app.config', fromlist=['x']).get_settings().llm_mode}`", "",
             f"Model: `{res['llm']['model']}`, samples per question: {res['llm']['samples']}, "
             f"Appendix C given as: `{res['llm']['appendix_mode']}`", "",
             "| Measure | Result | Target | Pass |", "|---|---|---|---|"]
    for k, v in TARGETS.items():
        lines.append(f"| {k.replace('_', ' ')} | {res[k]:.2f} | {v:.2f} | {'yes' if passed[k] else 'NO'} |")
    lines += ["", f"Impact pairs (system, control) flagged: {res['impact_pairs']}",
              f"Rule change to full reassessment: {res['rule_change_to_reassessed_seconds']} s (target: under 1 day)",
              f"Metric breach to ticket: {res['metric_to_ticket_seconds']} s (target: under 1 hour)",
              f"Audit chain intact: {res['audit_chain_intact']}", "", "## Tickets", ""]
    lines += [f"- {t['key']} {t['system']}: {t['title']} ({t['status']})" for t in res["tickets"]]
    lines += ["", "## Notes", ""] + ([f"- {n}" for n in notes] or ["- none"])
    out = Path(__file__).parent / (f"report-{res['llm']['model'].split('/')[-1]}-{res['llm']['appendix_mode']}.md"
                                   if st.llm_mode != "mock" else "report.md")
    out.write_text("\n".join(lines) + "\n")
    (out.with_suffix(".json")).write_text(json.dumps({k: v for k, v in res.items() if k != "tickets"}, indent=2, default=str))
    summary = {**{k: round(v, 3) if isinstance(v, float) else v for k, v in res.items() if k != "tickets"}, "all_targets_met": all(passed.values())}
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    out = main()
    sys.exit(0 if out["all_targets_met"] else 1)
