"""System registry (FR-04, FR-06, FR-08) and AIA import."""
from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..importers import aia as aia_import
from ..models import System
from ..security import CurrentUser
from . import audit, engine, tickets

AIA_LEVEL_KEYS = ("impact_level", "impactLevel", "level", "aia_level")


def parse_aia(aia: dict) -> tuple[str, int]:
    """Read the AIA id and impact level from an AIA results export.

    Accepts the official AIA tool export (github.com/canada-ca/aia-eia-js, "version" + "data"). That export
    has no impact level, so it is recomputed with the tool's own scoring rules, unless the caller gives
    "impact_level" (for example from the results PDF). Simple JSON with a level key (number or roman
    numeral) is also accepted. Anything else fails loudly.
    """
    if isinstance(aia.get("data"), dict) and "version" in aia:  # official AIA tool export
        pid = str(aia["data"].get("projectDetailsID", "")).strip()
        computed = aia_import.score(aia["data"], str(aia["version"]))
        aia = {**aia, "aia_id": aia.get("aia_id") or ("" if pid in ("N/A", "S.O.") else pid)}
        if not any(k in aia for k in AIA_LEVEL_KEYS):  # the export has no level: compute it as the AIA tool does
            aia["impact_level"] = computed["level"]
    level = next((aia[k] for k in AIA_LEVEL_KEYS if k in aia), None)
    if level is None and isinstance(aia.get("results"), dict):
        level = next((aia["results"][k] for k in AIA_LEVEL_KEYS if k in aia["results"]), None)
    if isinstance(level, str):
        level = {"I": 1, "II": 2, "III": 3, "IV": 4}.get(level.strip().upper().replace("LEVEL ", ""), level)
    try:
        level = int(level)
    except (TypeError, ValueError) as e:
        raise ValueError("The AIA file has no readable impact level (1 to 4).") from e
    if not 1 <= level <= 4:
        raise ValueError("The AIA impact level must be from 1 to 4.")
    return str(aia.get("aia_id") or aia.get("id") or aia.get("project_id") or ""), level


def register(db: Session, user: CurrentUser, data: dict, aia: dict) -> tuple[System, str, list[dict]]:
    aia_id, level = parse_aia(aia)
    n = len(list(db.scalars(select(System.id))))
    key = data.get("key") or f"SYS-{n + 1:03d}"
    external = str(data.get("client", "")).lower().startswith("external")
    group = data.get("group") or ("Client-facing decision support" if external and level >= 3 else "Internal operations")
    connector_key = secrets.token_urlsafe(24)
    s = System(tenant_id=user.tenant_id, key=key, name=data["name"], owner=data.get("owner", ""), intent=data.get("intent", ""),
               status=data.get("status", "Design"), funding=data.get("funding", ""), client=data.get("client", ""),
               objectives=data.get("objectives", ""), vendor=data.get("vendor", ""), group=group,
               genai=bool(data.get("genai", False)), aia_id=aia_id, impact_level=level,
               perf_metric=data.get("perf_metric", "accuracy"), perf_threshold=float(data.get("perf_threshold", 0.85)),
               fair_metric=data.get("fair_metric", "fairness_ratio"),
               connector_key_hash=hashlib.sha256(connector_key.encode()).hexdigest())
    db.add(s)
    db.flush()
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "System registered", key,
                 f"AIA {aia_id} level {level}; group {group}")
    changes = engine.reassess(db, user.tenant_id, "Initial assessment", system_keys=[key])
    open_n = sum(1 for c in changes if c["to"] == "unable")
    tickets.alert(db, user.tenant_id, "Info", f"{key} {s.name}: {open_n} evidence requests sent to the owner.",
                  f"{key} {s.name} : {open_n} demandes de preuves envoyées au responsable.", channel="Teams")
    return s, connector_key, changes


def update_aia(db: Session, user: CurrentUser, s: System, aia: dict) -> list[dict]:
    aia_id, level = parse_aia(aia)
    old = s.impact_level
    s.aia_id, s.impact_level = aia_id or s.aia_id, level
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "AIA updated", s.key, f"level {old} to {level}")
    return engine.reassess(db, user.tenant_id, f"AIA level {old} to {level}", system_keys=[s.key])


def check_connector(s: System, key: str) -> bool:
    return bool(s.connector_key_hash) and secrets.compare_digest(s.connector_key_hash, hashlib.sha256(key.encode()).hexdigest())


def rotate_connector_key(db: Session, s: System) -> str:
    k = secrets.token_urlsafe(24)
    s.connector_key_hash = hashlib.sha256(k.encode()).hexdigest()
    return k
