"""Access to the official sources bundled in seed/official (see seed/official/SOURCES.md)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from .importers import dadm_xml

SEED = Path(__file__).resolve().parent.parent / "seed"


@lru_cache
def catalog() -> dict:
    return yaml.safe_load((SEED / "catalog.yaml").read_text(encoding="utf-8"))


def dadm_versions() -> list[dict]:
    return [{"version": v["version"], "label": v["label"], "file": v["file"],
             "french": bool(v.get("file_fr") and (SEED / v["file_fr"]).exists())} for v in catalog()["dadm_official"]]


def dadm(version: str) -> dict:
    """Intake text and keyword arguments for intake.receive() for one official DADM version."""
    cat = catalog()
    v = next((x for x in cat["dadm_official"] if x["version"] == version), None)
    if not v:
        raise ValueError(f"No official DADM version {version}. Known: {', '.join(x['version'] for x in cat['dadm_official'])}")
    from .config import get_settings
    mode = get_settings().dadm_appendix
    text, meta = dadm_xml.load(SEED / v["file"], mode)
    meta["appendix_mode"] = mode
    kwargs = {"clause_keys": v["clause_keys"], "titles": cat.get("requirement_titles", {}),
              "defaults": cat.get("requirement_defaults", {})}
    fr = SEED / v["file_fr"] if v.get("file_fr") else None
    if fr and fr.exists():
        text_fr, meta_fr = dadm_xml.load(fr, mode)
        kwargs["text_fr"] = text_fr
        meta["fr"] = meta_fr
    else:
        meta["fr"] = None  # French file not supplied yet; see seed/official/SOURCES.md
    return {"text": text, "meta": meta, "label": v["label"], "kwargs": kwargs}


def dadm_latest_keys() -> dict:
    """Clause map, titles and defaults of the newest official version, for DADM text pasted by hand."""
    return dadm(catalog()["dadm_official"][-1]["version"])["kwargs"]
