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


FR_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?><doc title="Directive sur la prise de décisions automatisée"
 documentID="32592" versionID="4" language="fr"><chapters><chapter anchor="6" title="Exigences">
<chapter anchor="6.2" title="Transparence"><section><header><h4>Avis avant les décisions</h4></header><clauses>
<clause anchor="6.2.1">Fournir un avis par tous les modes de prestation de services utilisés, comme le prévoit l'annexe C.</clause>
</clauses></section></chapter>
<chapter anchor="6.3" title="Assurance de la qualité"><section><header><h4>Examen par les pairs</h4></header><clauses>
<clause anchor="6.3.7">Consulter les experts qualifiés appropriés, comme le prévoit l'annexe C.</clause></clauses></section>
<section><header><h4>Assurer la participation humaine</h4></header><clauses>
<clause anchor="6.3.13">Veiller à ce que le système permette la participation humaine, comme le prévoit l'annexe C.</clause>
</clauses></section></chapter></chapter></chapters><appendices><appendix anchor="C" title="Annexe C"><table><tbody>
<tr><th>Avis</th><td>Avis en langage clair.</td><td>Identique au niveau I</td><td>Avis.</td><td>Identique au niveau III</td></tr>
<tr><th>Examen par les pairs</th><td>Aucun</td><td>Consulter au moins un expert.</td><td>Identique au niveau II</td><td>Deux experts.</td></tr>
<tr><th>Assurer la participation humaine</th><td>Le système peut prendre des décisions.</td><td>Identique au niveau I</td>
<td colspan="2">La décision finale doit être prise par une personne.</td></tr>
</tbody></table></appendix></appendices></doc>"""


def test_french_xml_is_read_with_the_same_rules():
    """Test fixture in the TBS XML layout (short, written for the test); the real French files go in seed/official."""
    text, meta = dadm_xml.to_intake_text(FR_FIXTURE.encode())
    c = parse_clauses(text)
    assert meta["language"] == "fr" and meta["appendix_c_levels"] == {"notice": 1, "peer review": 2, "human": 3}
    assert c["6.2.1"].endswith("Annexe C : s'applique à tous les niveaux d'incidence.")
    assert c["6.3.7"].endswith("à partir du niveau d'incidence II.")
    from app.services.intake import _appendix_level
    assert _appendix_level(c["6.3.13"]) == 3
    en = parse_clauses(official.dadm("2025")["text"])
    assert _appendix_level(en["6.3.13"]) == _appendix_level(c["6.3.13"])  # the check intake runs on each clause
