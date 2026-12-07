"""Read models: dashboard, graph, trace and register export."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Alert,
    Control,
    Decision,
    Evidence,
    Finding,
    FindingHistory,
    Framework,
    PolicyException,
    Requirement,
    System,
    Ticket,
)
from .engine import applies, needs_review

SCORE = {"met": 1.0, "partial": 0.5, "unable": 0.0, "notmet": 0.0}


def finding_dict(f: Finding, lang: str = "en") -> dict:
    return {"key": f.key, "system": f.system.key, "control": f.control_key, "requirement": f.requirement.key,
            "requirement_version": f.requirement.version, "state": f.state, "engine_state": f.engine_state,
            "confidence": f.confidence, "explanation": (f.explanation_fr if lang == "fr" and f.explanation_fr else f.explanation_en),
            "explanation_en": f.explanation_en, "explanation_fr": f.explanation_fr, "evidence": f.evidence_keys,
            "metric": f.metric_snapshot, "engine_version": f.engine_version, "model_version": f.model_version,
            "prompt_version": f.prompt_version, "reviewed": f.reviewed, "needs_review": needs_review(f),
            "updated_at": f.updated_at.isoformat()}


def score(findings: list[Finding]) -> int:
    a = [f for f in findings if f.state != "na" and not f.retired]
    return round(sum(SCORE.get(f.state, 0) for f in a) / len(a) * 100) if a else 0


def system_dict(s: System, findings: list[Finding]) -> dict:
    live = [f for f in findings if not f.retired]
    counts = {k: sum(1 for f in live if f.state == k) for k in ("met", "partial", "unable", "notmet", "na")}
    return {"key": s.key, "name": s.name, "owner": s.owner, "intent": s.intent, "status": s.status, "funding": s.funding,
            "client": s.client, "objectives": s.objectives, "vendor": s.vendor, "group": s.group, "genai": s.genai,
            "aia_id": s.aia_id, "impact_level": s.impact_level, "aia_published": s.aia_published,
            "perf_metric": s.perf_metric, "perf_threshold": s.perf_threshold, "fair_metric": s.fair_metric,
            "needs_reassessment": s.needs_reassessment, "score": score(live), "counts": counts}


def dashboard(db: Session, tenant_id: int) -> dict:
    systems = list(db.scalars(select(System).where(System.tenant_id == tenant_id)))
    fs = list(db.scalars(select(Finding).where(Finding.tenant_id == tenant_id, Finding.retired.is_(False))))
    by_sys = {s.id: [f for f in fs if f.system_id == s.id] for s in systems}
    return {
        "systems": [system_dict(s, by_sys[s.id]) for s in systems],
        "score": score(fs),
        "not_met": sum(1 for f in fs if f.state == "notmet"),
        "review_queue": sum(1 for f in fs if needs_review(f)),
        "open_tickets": len(list(db.scalars(select(Ticket.id).where(Ticket.tenant_id == tenant_id, Ticket.status.in_(["open", "on_hold"]))))),
        "alerts": [{"severity": a.severity, "en": a.text_en, "fr": a.text_fr, "at": a.at.isoformat()}
                   for a in db.scalars(select(Alert).where(Alert.tenant_id == tenant_id).order_by(Alert.id.desc()).limit(8))],
    }


def graph(db: Session, tenant_id: int, system_key: str | None = None, include_evidence: bool = False,
          include_na: bool = False, include_retired: bool = False) -> dict:
    nodes, edges = {}, []

    def node(i, kind, label, **data):
        nodes.setdefault(i, {"id": i, "kind": kind, "label": label, **data})

    q = select(Requirement).where(Requirement.status.in_(["active", "retired"] if include_retired else ["active"]))
    for fw in db.scalars(select(Framework)):
        node(f"FW:{fw.code}", "framework", fw.code, name=fw.name_en)
    for r in db.scalars(q):
        rid = f"R:{r.key}:{r.version}"
        node(rid, "requirement", f"{r.key} v{r.version}", status=r.status, title=r.title_en, min_level=r.min_level, criteria=r.criteria)
        edges.append({"source": f"FW:{r.framework.code}", "target": rid, "retired": r.status != "active"})
        for c in db.scalars(select(Control).where(Control.requirement_key == r.key)):
            node(f"C:{c.key}", "control", c.key, title=c.title_en, type=c.type)
            edges.append({"source": rid, "target": f"C:{c.key}", "retired": r.status != "active"})
    sq = select(System).where(System.tenant_id == tenant_id)
    if system_key:
        sq = sq.where(System.key == system_key)
    for s in db.scalars(sq):
        node(f"S:{s.key}", "system", f"{s.key} {s.name}", impact_level=s.impact_level)
        for f in db.scalars(select(Finding).where(Finding.system_id == s.id, Finding.retired.is_(False))):
            if f.state == "na" and not include_na:
                continue
            evs = list(db.scalars(select(Evidence).where(Evidence.system_id == s.id, Evidence.control_key == f.control_key))) if include_evidence else []
            if evs:
                for e in evs:
                    node(f"E:{e.key}", "evidence", e.key, title=e.title)
                    edges.append({"source": f"C:{f.control_key}", "target": f"E:{e.key}"})
                    edges.append({"source": f"E:{e.key}", "target": f"S:{s.key}", "state": f.state, "finding": f.key})
            else:
                edges.append({"source": f"C:{f.control_key}", "target": f"S:{s.key}", "state": f.state, "finding": f.key})
    return {"nodes": list(nodes.values()), "edges": edges}


def trace(db: Session, f: Finding) -> dict:
    r, s = f.requirement, f.system
    ctl = db.scalar(select(Control).where(Control.key == f.control_key))
    evs = list(db.scalars(select(Evidence).where(Evidence.key.in_(f.evidence_keys or ["-"]))))
    return {
        "finding": finding_dict(f),
        "policy_source": {"framework": r.framework.code, "framework_name": r.framework.name_en, "clause": r.clause_ref,
                          "source_version_id": r.source_version_id},
        "requirement": {"key": r.key, "version": r.version, "status": r.status, "title": r.title_en, "text": r.text, "text_fr": r.text_fr, "min_level": r.min_level,
                        "genai_only": r.genai_only, "criteria": r.criteria, "approved_by": r.approved_by},
        "applicability": {"system": s.key, "aia_id": s.aia_id, "impact_level": s.impact_level, "applies": applies(r, s)},
        "control": {"key": ctl.key, "title": ctl.title_en, "type": ctl.type, "rubric": ctl.rubric},
        "evidence": [{"key": e.key, "title": e.title, "ref": e.ref, "sha256": e.sha256, "languages": e.languages,
                      "provided_by": e.provided_by, "role": e.provided_role, "authorized": e.authorized,
                      "at": e.created_at.isoformat()} for e in evs],
        "history": [{"state": h.state, "confidence": h.confidence, "reason": h.reason, "at": h.at.isoformat()}
                    for h in db.scalars(select(FindingHistory).where(FindingHistory.finding_id == f.id).order_by(FindingHistory.id))],
        "decisions": [{"by": d.by, "role": d.role, "from": d.from_state, "to": d.to_state, "note": d.note, "at": d.at.isoformat()}
                      for d in db.scalars(select(Decision).where(Decision.finding_id == f.id).order_by(Decision.id))],
        "exceptions": [{"key": x.key, "until": x.until.isoformat(), "condition": x.condition, "approved_by": x.approved_by}
                       for x in db.scalars(select(PolicyException).where(PolicyException.finding_id == f.id))],
        "tickets": [{"key": t.key, "title": t.title, "status": t.status, "due": t.due.isoformat()}
                    for t in db.scalars(select(Ticket).where(Ticket.finding_id == f.id))],
    }


# Column names of the published GC AI Register (Open Government Portal dataset fcbc0200-...).
REGISTER_FIELDS = ("ai_register_id", "name_ai_system_en", "name_ai_system_fr", "government_organization",
                   "description_ai_system_en", "ai_system_primary_users_en", "developed_by_en", "vendor_information",
                   "ai_system_status_en", "status_date", "ai_system_capabilities_en", "data_sources_en",
                   "involves_personal_information", "personal_information_banks_en", "notification_ai",
                   "ai_system_results_en")
STATUS_EN = {"Production": "In production", "Pilot": "In development", "Design": "In development", "Retired": "Retired"}


def register_export(db: Session, tenant_id: int, dept_name: str) -> list[dict]:
    """Only approved, publishable fields, in the GC AI Register layout. Values already published in the
    register are kept; fields the platform knows fill the gaps."""
    out = []
    for s in db.scalars(select(System).where(System.tenant_id == tenant_id)):
        if s.status not in ("Production", "Pilot") or not s.aia_published:
            continue
        reg = s.register or {}
        rec = {f: reg.get(f, "") for f in REGISTER_FIELDS}
        derived = {"name_ai_system_en": s.name, "government_organization": dept_name, "description_ai_system_en": s.intent,
                   "vendor_information": s.vendor, "ai_system_status_en": STATUS_EN.get(s.status, s.status)}
        for k, v in derived.items():
            rec[k] = rec[k] or v
        rec["platform_system_id"] = s.key
        rec["aia_reference"] = s.aia_id
        rec["impact_level"] = s.impact_level
        out.append(rec)
    return out


def register_entry(e, mine: set[str]) -> dict:
    r = e.row
    return {"register_id": e.register_id, "name": e.name_en, "name_fr": r.get("name_ai_system_fr", ""),
            "organization": e.organization, "status": e.status_en, "primary_users": e.primary_users,
            "personal_info": e.personal_info, "notification": r.get("notification_ai", ""),
            "developed_by": r.get("developed_by_en", ""), "screening": e.screening,
            "linked_system": e.linked_system if e.linked_system in mine else ("(other department)" if e.linked_system else "")}


def register_summary(rows: list) -> dict:
    from collections import Counter

    def c(f):
        return dict(Counter(f(e) or "(blank)" for e in rows).most_common())
    return {"total": len(rows), "source": rows[0].source if rows else "",
            "by_status": c(lambda e: e.status_en), "by_personal_info": c(lambda e: e.personal_info),
            "by_primary_users": c(lambda e: e.primary_users), "by_screening": c(lambda e: e.screening),
            "by_notification": c(lambda e: e.row.get("notification_ai", "")),
            "top_organizations": dict(list(c(lambda e: e.organization.split(" / ")[0]).items())[:10]),
            "linked_to_governed_systems": sum(1 for e in rows if e.linked_system)}
