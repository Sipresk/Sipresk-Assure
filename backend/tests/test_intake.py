from pathlib import Path

from app.services.intake import diff_clauses, parse_clauses

SEED = Path(__file__).resolve().parent.parent / "seed" / "policies"


def test_parse_clauses():
    c = parse_clauses((SEED / "dadm_v2.md").read_text())
    assert list(c) == [str(i) for i in range(1, 9)]
    assert c["3"].startswith("Human involvement.")


def test_diff_v2_v3():
    old = parse_clauses((SEED / "dadm_v2.md").read_text())
    new = parse_clauses((SEED / "dadm_v3.md").read_text())
    d = {x["clause"]: x["change"] for x in diff_clauses(old, new)}
    assert d == {"1": "modified", "4": "modified", "5": "modified", "9": "added", "8": "retired"}


def test_moved_clause_detected():
    old = {"1": "Same words here in this clause.", "2": "Other."}
    new = {"1": "Same words here in this clause.", "3": "Other."}
    d = diff_clauses(old, new)
    assert d == [{"clause": "3", "change": "moved", "from": "2", "new": "Other."}]
