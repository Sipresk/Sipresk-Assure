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
    return [{"version": v["version"], "label": v["label"], "file": v["file"]} for v in catalog()["dadm_official"]]


def dadm(version: str) -> dict:
    """Intake text and keyword arguments for intake.receive() for one official DADM version."""
    cat = catalog()
    v = next((x for x in cat["dadm_official"] if x["version"] == version), None)
    if not v:
        raise ValueError(f"No official DADM version {version}. Known: {', '.join(x['version'] for x in cat['dadm_official'])}")
    text, meta = dadm_xml.load(SEED / v["file"])
    return {"text": text, "meta": meta, "label": v["label"],
            "kwargs": {"clause_keys": v["clause_keys"], "titles": cat.get("requirement_titles", {}),
                       "defaults": cat.get("requirement_defaults", {})}}


def dadm_latest_keys() -> dict:
    """Clause map, titles and defaults of the newest official version, for DADM text pasted by hand."""
    return dadm(catalog()["dadm_official"][-1]["version"])["kwargs"]
