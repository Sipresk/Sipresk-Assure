"""Real published records: GC AI Register, AIA exports and the CBSA peer review."""
import json

from conftest import H

from app.importers import aia
from app.official import SEED


def finding(client, user, system, control):
    return next(f for f in client.get(f"/findings?system={system}", headers=H(user)).json() if f["control"] == control)


def test_aia_export_answers_become_evidence():
    d = aia.load(SEED / "official/aia/cbsa-cres-reportin-en.json")
    assert aia.summary(d)["project_id"] == "PRJ-00005299"
    ev = {(e["field"], e["answer"]) for e in aia.answers_to_evidence(d["data"], d["version"])}
    assert ("fairnessImplementation8", "No") in ev and ("fairnessImplementation5", "No") in ev  # no version per decision, no change log
    i = aia.load(SEED / "official/aia/ircc-work-permit-triage-2023.json")
    ircc = {(e["field"], e["answer"]) for e in aia.answers_to_evidence(i["data"], i["version"])}
    assert ("privacyImplementation1", "No") in ircc and ("fairnessImplementation8", "Yes") in ircc


def test_real_systems_are_assessed(client):
    systems = client.get("/systems", headers=H("goc-auditor")).json()
    assert len(systems) == 39  # every published AIA in the corpus
    f = finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-BIAS")
    assert f["state"] == "unable" and "No fairness threshold" in f["explanation"]
    assert finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-DOCUMENT")["state"] == "partial"
    assert finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-PEER")["state"] == "met"
    assert finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-BIAS-TEST")["state"] == "partial"
    assert finding(client, "goc-auditor", "SYS-IRCC-WP", "CTL-PEER")["state"] == "unable"
    assert finding(client, "goc-auditor", "SYS-IRCC-WP", "CTL-HUMAN")["state"] == "na"  # level II
    f = finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-DOCUMENT")
    t = client.get(f"/findings/{f['key']}/trace", headers=H("goc-auditor")).json()
    assert all(e["ref"].startswith("aia://cbsa-cres-reportin-en.json#") for e in t["evidence"])
    assert t["policy_source"]["clause"] == "6.2.8" and "Documenting the decisions" in t["requirement"]["text"]


def test_policy_change_reaches_every_department(client):
    sid = client.post("/intake/sources", json={"framework": "DADM", "version": "2025", "official": "2025"},
                      headers=H("admin")).json()["source_version_id"]
    ap = client.post(f"/intake/sources/{sid}/approve", json={}, headers=H("admin")).json()
    assert set(ap["impact_runs"]) == {"ssc", "goc"}
    runs = client.get("/impact", headers=H("goc-reviewer")).json()
    assert runs and {"SYS-IRCC-WP", "SYS-CBSA-CRES"} <= set(runs[0]["report"]["systems"])
    client.post(f"/impact/{runs[0]['id']}/reassess", headers=H("goc-reviewer"))
    assert finding(client, "goc-auditor", "SYS-IRCC-WP", "CTL-DATA-GOV")["state"] == "partial"  # no PIA (AIA Q34)
    assert finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-GBA")["state"] == "met"
    assert finding(client, "goc-auditor", "SYS-CBSA-CRES", "CTL-APPROVAL")["state"] == "unable"  # now level I and up


def test_gc_register(client):
    s = client.get("/gc-register/summary", headers=H("owner")).json()
    assert s["total"] == 412 and s["linked_to_governed_systems"] == 21
    r = client.get("/gc-register?q=engagement%20system%20(cres)", headers=H("owner")).json()
    assert r["total"] == 1 and r["items"][0]["register_id"] == "2526-CBSA-ASFC-003"
    assert r["items"][0]["linked_system"] == "(other department)"
    mine = client.get("/gc-register/2526-CBSA-ASFC-003", headers=H("goc-auditor")).json()
    assert mine["linked_system"] == "SYS-CBSA-CRES" and mine["row"]["involves_personal_information"] == "Y"


def test_register_new_system_from_official_aia_export(client):
    d = json.loads((SEED / "official/aia/cbsa-cres-reportin-en.json").read_text())
    r = client.post("/systems", headers=H("owner"), json={"name": "Copy of CRES", "aia": d})
    assert r.status_code == 201, r.text  # level recomputed from the answers, as the AIA tool does
    s = client.get(f"/systems/{r.json()['system']}", headers=H("owner")).json()
    assert (s["aia_id"], s["impact_level"]) == ("PRJ-00005299", 2)


def test_aia_scoring_matches_published_results():
    import csv
    cat = {r["aia_id"]: r for r in csv.DictReader(open(SEED / "official/aia-corpus/aia_catalogue.csv", encoding="utf-8"))}
    rows = [json.loads(x) for x in (SEED / "official/aia-corpus/aia_answers.jsonl").read_text().splitlines() if x.strip()]
    ok = sum(aia.score(r["answers"], cat[r["aia_id"]]["tool_version"])["level"] == int(cat[r["aia_id"]]["published_level"])
             for r in rows)
    assert len(rows) == 32 and ok >= 30
    d = aia.load(SEED / "official/aia/ircc-work-permit-triage-2023.json")
    sc = aia.score(d["data"], d["version"])
    assert (sc["raw"], sc["mitigation"], sc["level"]) == (52, 35, 2)  # same as the results PDF
