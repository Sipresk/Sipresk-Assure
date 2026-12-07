from app import official
from app.importers import dadm_xml
from app.official import SEED
from app.services.intake import diff_by_key, diff_clauses, parse_clauses


def test_official_xml_reads_section_6_and_appendix_c():
    t19, m19 = dadm_xml.load(SEED / "official/dadm-2019-archived-2023-04-24-en.xml")
    t25, m25 = dadm_xml.load(SEED / "official/dadm-2025-06-24-en.xml")
    c19, c25 = parse_clauses(t19), parse_clauses(t25)
    assert len(c19) == 24 and len(c25) == 27
    assert c25["6.3.7"].startswith("Peer review.") and "from impact level II" in c25["6.3.7"]
    # Appendix C: notice, training and approval moved down to level I in 2025
    assert (m19["appendix_c_levels"]["notice"], m25["appendix_c_levels"]["notice"]) == (2, 1)
    assert (m19["appendix_c_levels"]["approval"], m25["appendix_c_levels"]["approval"]) == (3, 1)
    assert m25["appendix_c_levels"]["human"] == 3 and m25["appendix_c_levels"]["gender"] == 2
    assert "contingency" in m19["appendix_c_levels"] and "contingency" not in m25["appendix_c_levels"]


def test_diff_by_key_follows_renumbered_clauses():
    old, new = official.dadm("2019"), official.dadm("2025")
    d = {x["key"]: x for x in diff_by_key(parse_clauses(old["text"]), old["kwargs"]["clause_keys"],
                                          parse_clauses(new["text"]), new["kwargs"]["clause_keys"], "DADM")}
    assert d["R-PEER"]["change"] == "modified" and (d["R-PEER"]["from"], d["R-PEER"]["clause"]) == ("6.3.4", "6.3.7")
    assert {k for k, v in d.items() if v["change"] == "added"} == {
        "R-COMPONENTS", "R-HUMAN-RIGHTS", "R-FEEDBACK", "R-DATA-GOV", "R-GBA", "R-INTEGRITY", "R-REPORT-FAIR"}
    assert {k for k, v in d.items() if v["change"] == "retired"} == {
        "R-AIA-PUBLISH", "R-SOURCE-CODE", "R-SOURCE-ACCESS", "R-CONTINGENCY"}


def test_moved_clause_detected():
    old = {"1": "Same words here in this clause.", "2": "Other."}
    new = {"1": "Same words here in this clause.", "3": "Other."}
    d = diff_clauses(old, new)
    assert d == [{"clause": "3", "change": "moved", "from": "2", "new": "Other."}]
    k = diff_by_key(old, {"2": "R-X"}, new, {"3": "R-X"}, "T")
    assert k == [{"key": "R-X", "clause": "3", "change": "moved", "from": "2", "new": "Other."}]
