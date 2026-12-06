"""Append-only, hash-chained audit log (FR-15, FR-17, NFR-05).

Each entry stores the SHA-256 of the entry before it. Changing any past entry breaks every hash
after it, which verify() detects. In production, also restrict UPDATE/DELETE on audit_log at the
database level (see deploy/sql/hardening.sql) and anchor the latest hash daily to external storage.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AuditEntry, Counter

GENESIS = "GENESIS"


def _hash(prev: str, seq: int, at: str, actor: str, role: str, action: str, target: str, detail: str) -> str:
    msg = "|".join([prev, str(seq), at, actor, role, action, target, detail])
    return hashlib.sha256(msg.encode()).hexdigest()


def append(db: Session, tenant_id: int, actor: str, role: str, action: str, target: str, detail: str = "") -> AuditEntry:
    last = db.scalar(select(AuditEntry).where(AuditEntry.tenant_id == tenant_id).order_by(AuditEntry.seq.desc()).limit(1))
    seq = (last.seq + 1) if last else 1
    prev = last.hash if last else GENESIS
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    e = AuditEntry(tenant_id=tenant_id, seq=seq, at=at, actor=actor, role=role, action=action, target=target,
                   detail=detail, prev_hash=prev, hash=_hash(prev, seq, at, actor, role, action, target, detail))
    db.add(e)
    db.flush()
    return e


def verify(db: Session, tenant_id: int) -> dict:
    prev = GENESIS
    n = 0
    for e in db.scalars(select(AuditEntry).where(AuditEntry.tenant_id == tenant_id).order_by(AuditEntry.seq)):
        n += 1
        expect = _hash(prev, e.seq, e.at, e.actor, e.role, e.action, e.target, e.detail)
        if e.prev_hash != prev or e.hash != expect or e.seq != n:
            return {"intact": False, "broken_at": e.seq, "checked": n}
        prev = e.hash
    return {"intact": True, "checked": n, "head": prev}


def next_key(db: Session, prefix: str, start: int = 1000) -> str:
    c = db.get(Counter, prefix)
    if not c:
        c = Counter(name=prefix, value=start)
        db.add(c)
    c.value += 1
    db.flush()
    return f"{prefix}-{c.value}"


def count(db: Session, tenant_id: int) -> int:
    return db.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.tenant_id == tenant_id)) or 0
