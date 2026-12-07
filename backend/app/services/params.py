"""Department operating parameters (values the policy leaves to the department)."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Control, OperatingParameter, System
from ..security import CurrentUser
from . import audit, engine

KNOWN = {
    "fairness.min_ratio": "Lowest acceptable fairness ratio (for example disparate impact ratio) for outcome monitoring "
                          "(DADM 6.3.2). The DADM sets no number.",
}


def get(db: Session, tenant_id: int, key: str, system_key: str = "") -> OperatingParameter | None:
    """System value first, then the department value."""
    for sk in ([system_key] if system_key else []) + [""]:
        p = db.scalar(select(OperatingParameter).where(OperatingParameter.tenant_id == tenant_id, OperatingParameter.key == key,
                                                      OperatingParameter.system_key == sk, OperatingParameter.status == "active"))
        if p:
            return p
    return None


def as_dict(p: OperatingParameter) -> dict:
    return {"id": p.id, "key": p.key, "system": p.system_key or None, "value": p.value, "source": p.source, "set_by": p.set_by,
            "status": p.status, "valid_from": p.valid_from.isoformat(), "valid_to": p.valid_to.isoformat() if p.valid_to else None,
            "meaning": KNOWN.get(p.key, "")}


def set_value(db: Session, user: CurrentUser, key: str, value: float, source: str, system_key: str = "") -> tuple[OperatingParameter, list]:
    if key not in KNOWN:
        raise ValueError(f"Unknown parameter {key}. Known: {', '.join(KNOWN)}")
    if not source.strip():
        raise ValueError("Say where the value comes from (a policy, standard or decision record).")
    if system_key and not db.scalar(select(System.id).where(System.tenant_id == user.tenant_id, System.key == system_key)):
        raise ValueError(f"No system {system_key} in your tenant.")
    old = db.scalar(select(OperatingParameter).where(OperatingParameter.tenant_id == user.tenant_id, OperatingParameter.key == key,
                                                    OperatingParameter.system_key == system_key, OperatingParameter.status == "active"))
    now = datetime.now(UTC)
    if old:
        old.status, old.valid_to = "retired", now
    p = OperatingParameter(tenant_id=user.tenant_id, key=key, system_key=system_key, value=float(value), source=source.strip(),
                           set_by=f"{user.display_name} ({user.role_name})", valid_from=now)
    db.add(p)
    db.flush()
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Operating parameter set", f"{key}{'@' + system_key if system_key else ''}",
                 f"{old.value if old else 'none'} to {value}; source: {source.strip()[:200]}")
    metric_ctls = [c.key for c in db.scalars(select(Control).where(Control.type == "metric"))]
    changes = engine.reassess(db, user.tenant_id, f"Parameter {key} set to {value}",
                              system_keys=[system_key] if system_key else None, control_keys=metric_ctls)
    return p, changes
