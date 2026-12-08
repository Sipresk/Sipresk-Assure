"""Ticket lifecycle and alerts (FR-22).

Rules
- A finding gets worse and is not OK: open a ticket (one open ticket per finding, no duplicates).
  If a resolved ticket exists for it, re-open that ticket instead.
- A finding becomes met or not applicable: close its ticket automatically.
- An owner marks a ticket resolved: the control is reassessed; if still failing, the ticket re-opens.
- A reviewer grants an exception: the ticket goes on hold until the exception ends.
- A ticket passes its due date while still open: it is escalated (severity raised, new due date,
  alert to the approver role and the department channel). Each further miss escalates again.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Alert, Finding, Ticket
from . import audit
from .itsm import get_adapter, send_notification

RANK = {"met": 0, "na": 0, "partial": 1, "unable": 1, "notmet": 2}
LABEL = {"met": "Met", "partial": "Partially met", "notmet": "Not met", "na": "Not applicable", "unable": "Unable to determine"}
LABEL_FR = {"met": "Respecté", "partial": "Partiellement respecté", "notmet": "Non respecté", "na": "Sans objet",
            "unable": "Impossible à déterminer"}


def alert(db: Session, tenant_id: int, severity: str, en: str, fr: str = "", channel: str = "Teams + email") -> Alert:
    a = Alert(tenant_id=tenant_id, severity=severity, text_en=en, text_fr=fr or en, channel=channel)
    a.delivered = send_notification(channel, en)
    db.add(a)
    db.flush()
    return a


def _open_ticket(db: Session, f: Finding) -> Ticket | None:
    return db.scalar(select(Ticket).where(Ticket.finding_id == f.id, Ticket.status.in_(["open", "on_hold"])))


def on_finding_change(db: Session, f: Finding, from_state: str) -> None:
    s = get_settings()
    sys = f.system
    adapter = get_adapter()
    if RANK[f.state] == 0:
        close_all(db, f, f"is now {LABEL[f.state].lower()}", f"est maintenant {LABEL_FR[f.state].lower()}")
        return
    if RANK[f.state] <= RANK.get(from_state, 0) and from_state != "none":
        return
    if from_state == "none":
        return  # first assessment of a new control: owner gets an evidence request instead
    sev = "High" if f.state == "notmet" else "Medium"
    due = datetime.now(timezone.utc) + timedelta(days=s.sla_days_high if sev == "High" else s.sla_days_medium)
    title = f"{f.control_key}: {LABEL.get(from_state, from_state)} to {LABEL[f.state]}"
    t = _open_ticket(db, f)
    if t:
        t.title, t.severity, t.due = title, sev, due
        return
    t = db.scalar(select(Ticket).where(Ticket.finding_id == f.id, Ticket.status == "resolved"))
    if t:
        t.status, t.reopen_count, t.title, t.severity, t.due = "open", t.reopen_count + 1, title, sev, due
        audit.append(db, f.tenant_id, "Platform", "System process", "Ticket re-opened", t.key, title)
    else:
        key = audit.next_key(db, "ITSM", 20870)
        ext = adapter.create(title, f"{sys.key} {sys.name}\n{f.explanation_en}", sev, sys.owner)
        t = Ticket(tenant_id=f.tenant_id, key=key, external_id=ext, finding_id=f.id, title=title, severity=sev,
                   assignee=sys.owner, due=due)
        db.add(t)
        db.flush()
        audit.append(db, f.tenant_id, "Platform", "System process", "Ticket opened", key, f"{sys.key} {title}")
    alert(db, f.tenant_id, sev, f"{sys.key} {sys.name}: {f.control_key} is now {LABEL[f.state].lower()}. Ticket {t.key}, due {due.date()}.",
          f"{sys.key} {sys.name} : {f.control_key} est maintenant {LABEL_FR[f.state].lower()}. Billet {t.key}, échéance {due.date()}.")


def close_all(db: Session, f: Finding, why_en: str, why_fr: str) -> None:
    sys = f.system
    adapter = get_adapter()
    for t in db.scalars(select(Ticket).where(Ticket.finding_id == f.id, Ticket.status != "closed")):
        t.status, t.closed_at = "closed", datetime.now(timezone.utc)
        if t.external_id:
            adapter.update(t.external_id, "closed", f"Control {why_en}")
        audit.append(db, f.tenant_id, "Platform", "System process", "Ticket auto-closed", t.key, f"{f.key} {why_en}")
        alert(db, f.tenant_id, "Info", f"{sys.key} {sys.name}: {f.control_key} {why_en}. Ticket {t.key} closed.",
              f"{sys.key} {sys.name} : {f.control_key} {why_fr}. Billet {t.key} fermé.")


def hold_for_exception(db: Session, f: Finding, until: datetime) -> None:
    t = _open_ticket(db, f)
    if t:
        t.status, t.due = "on_hold", until
        audit.append(db, f.tenant_id, "Platform", "System process", "Ticket on hold", t.key, f"Exception until {until.date()}")


ESCALATE_TO = {1: "Approver", 2: "Department AI governance lead"}


def escalate_overdue(db: Session, tenant_id: int, now: datetime | None = None) -> list[Ticket]:
    """Escalate open tickets past their due date (active governance control, Amendment 001)."""
    s = get_settings()
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    out = []
    for t in db.scalars(select(Ticket).where(Ticket.tenant_id == tenant_id, Ticket.status == "open")):
        due = t.due if t.due.tzinfo else t.due.replace(tzinfo=timezone.utc)
        if due >= now:
            continue
        t.escalation_level += 1
        t.severity = "High"
        t.due = now + timedelta(days=s.sla_days_high)
        to = ESCALATE_TO.get(t.escalation_level, ESCALATE_TO[2])
        f = db.get(Finding, t.finding_id)
        audit.append(db, tenant_id, "Platform", "System process", "Ticket escalated", t.key,
                     f"Overdue; level {t.escalation_level}; escalated to {to}")
        alert(db, tenant_id, "High",
              f"Overdue: {f.system.key} ticket {t.key} ({t.title}) escalated to {to}, level {t.escalation_level}. New due {t.due.date()}.",
              f"En retard : billet {t.key} de {f.system.key} ({t.title}) transmis à {to}, niveau {t.escalation_level}. "
              f"Nouvelle échéance {t.due.date()}.")
        out.append(t)
    return out
