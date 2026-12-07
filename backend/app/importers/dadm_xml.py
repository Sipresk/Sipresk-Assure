"""Read the official DADM XML (tbs-sct.canada.ca/pol/doc-eng.aspx?id=32592, "XML" download).

The output is plain intake text, one numbered clause per line, so the normal intake module can
diff versions and draft requirements. Only section 6 (the obligations) is used. Sub-clauses such as
6.2.6.1 are joined to their parent. For clauses that say "as prescribed in Appendix C", the
lowest impact level at which Appendix C sets a requirement is read from the table and added as a
sentence, so the level is stated in the text the model (or a person) reads.
"""
from __future__ import annotations

import re
from pathlib import Path

from defusedxml import ElementTree as ET

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV"}
# Appendix C row -> words that identify the clause pointing to it
ROW_WORDS = [
    ("notice", ("providing notice",)),
    ("explanation", ("explanation",)),
    ("peer review", ("qualified expert",)),
    ("gender", ("gender-based",)),
    ("training", ("training",)),
    ("contingency", ("contingency",)),
    ("human", ("human involvement", "human intervention")),
    ("approval", ("approvals",)),
]


def _text(el) -> str:
    t = re.sub(r"\s+", " ", " ".join(el.itertext())).strip()
    return re.sub(r"\(\s+", "(", re.sub(r"\s+([.,;:)’])", r"\1", t)).replace("’ ", "’")


def appendix_c_levels(root) -> dict[str, int]:
    """Lowest level (1 to 4) with a requirement, per Appendix C row. Expands colspan cells."""
    out: dict[str, int] = {}
    app = next((a for a in root.iter("appendix") if a.get("anchor") == "C"), None)
    if app is None:
        return out
    for tr in app.iter("tr"):
        th = tr.find("th")
        tds = tr.findall("td")
        if th is None or not tds:
            continue
        name = _text(th).lower()
        cells: list[str] = []
        for td in tds:
            cells += [_text(td)] * int(td.get("colspan", "1"))
        cells = cells[:4]
        row = next((r for r, _ in ROW_WORDS if name.startswith(r) or (r == "human" and "human" in name)), None)
        if not row:
            continue
        if row == "human":  # level I and II text allow full automation; the obligation starts where a human must decide
            lvl = next((i + 1 for i, c in enumerate(cells) if "final decision must be made by a human" in c.lower()), 1)
        else:
            lvl = next((i + 1 for i, c in enumerate(cells)
                        if c.lower().strip(" .") not in ("none", "") and not c.lower().startswith("none")), 4)
        out[row] = lvl
    return out


def _row_for(text: str) -> str | None:
    t = text.lower()
    if "appendix c" not in t or "applying the relevant requirements" in t:
        return None
    for row, words in ROW_WORDS:
        if any(w in t for w in words):
            return row
    return None


def clauses(root) -> list[tuple[str, str, str]]:
    """(anchor, heading, text) for every clause numbered 6.x.y, sub-clauses merged."""
    out: list[tuple[str, str, str]] = []

    def walk(el, heading: str):
        for ch in list(el):
            tag = ch.tag
            if tag == "chapter":
                walk(ch, ch.get("title") or heading)
            elif tag == "section":
                h = ch.find(".//h4")
                walk(ch, _text(h) if h is not None else heading)
            elif tag == "clause":
                a = ch.get("anchor", "")
                h3 = ch.find("h3")
                if re.fullmatch(r"6\.\d+\.\d+", a):
                    out.append((a, heading, _text(ch)))
                else:
                    walk(ch, _text(h3) if h3 is not None else heading)
            else:
                walk(ch, heading)

    ch6 = next(c for c in root.iter("chapter") if c.get("anchor") == "6")
    walk(ch6, ch6.get("title", ""))
    return out


def to_intake_text(xml: str | bytes) -> tuple[str, dict]:
    root = ET.fromstring(xml)
    levels = appendix_c_levels(root)
    meta = {"title": root.get("title", ""), "document_id": root.get("documentID"), "version_id": root.get("versionID"),
            "appendix_c_levels": levels}
    lines = [f"# {meta['title']} (official text, TBS document {meta['document_id']}, version {meta['version_id']})",
             "# Section 6 only. Appendix C levels are added as a sentence where a clause points to Appendix C."]
    for anchor, heading, text in clauses(root):
        row = _row_for(text)
        extra = ""
        if row and row in levels:
            lvl = levels[row]
            extra = (" Appendix C: this applies at all impact levels." if lvl == 1
                     else f" Appendix C: this applies from impact level {ROMAN[lvl]} and up.")
        head = heading.rstrip(".")
        lines.append(f"{anchor}. {head[:1].upper() + head[1:]}. {text}{extra}")
    return "\n".join(lines) + "\n", meta


def load(path: str | Path) -> tuple[str, dict]:
    return to_intake_text(Path(path).read_bytes())
