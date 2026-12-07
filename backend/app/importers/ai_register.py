"""Read the GC AI Register (Open Government Portal dataset fcbc0200-79ba-4fa4-94a6-00e32facea6b, CSV)."""
from __future__ import annotations

import csv
import io
from pathlib import Path

FIELDS = ("ai_register_id", "name_ai_system_en", "name_ai_system_fr", "government_organization", "description_ai_system_en",
          "description_ai_system_fr", "ai_system_primary_users_en", "ai_system_primary_users_fr", "developed_by_en",
          "developed_by_fr", "vendor_information", "ai_system_status_en", "ai_system_status_fr", "status_date",
          "ai_system_capabilities_en", "ai_system_capabilities_fr", "data_sources_en", "data_sources_fr",
          "involves_personal_information", "personal_information_banks_en", "personal_information_banks_fr",
          "notification_ai", "ai_system_results_en", "ai_system_results_fr")


def read(path: str | Path) -> list[dict]:
    text = Path(path).read_bytes().decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    missing = [f for f in FIELDS if rows and f not in rows[0]]
    if missing:
        raise ValueError(f"Not the GC AI Register layout; missing columns: {', '.join(missing)}")
    return [{k: (r.get(k) or "").strip() for k in FIELDS} for r in rows]


def screening_hint(row: dict) -> str:
    """A first sort for analysts, not a scope decision. The DADM covers administrative decisions about
    clients; systems used by the public or using personal information are the ones to check first."""
    users = row["ai_system_primary_users_en"].lower()
    public = "public" in users and not users.startswith("neither")
    pi = row["involves_personal_information"].upper() == "Y"
    if public and pi:
        return "check first"
    if public or pi:
        return "check"
    return "likely out of scope"
