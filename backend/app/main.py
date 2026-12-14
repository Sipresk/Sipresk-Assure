"""HTTP API. OpenAPI docs at /docs. Every route is scoped to the caller's tenant."""
from __future__ import annotations

import hashlib
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import llm, official
from .config import get_settings
from .db import create_all, get_session
from .models import (
    Alert,
    AuditEntry,
    Control,
    Decision,
    Evidence,
    Finding,
    Framework,
    ImpactRun,
    OperatingParameter,
    PolicyException,
    RegisterEntry,
    Requirement,
    SourceVersion,
    System,
    Tenant,
    Ticket,
)
from .privacy import PrivacyBlocked
from .security import CurrentUser, get_user
from .services import audit, engine, impact, intake, monitoring, params, registry, tickets, views


@asynccontextmanager
async def lifespan(_app):
    create_all()
    yield


app = FastAPI(title="Sipresk Assure API", version="0.5.0", lifespan=lifespan,
              description="TRL 5 build. Tenant-scoped API for registry, assessment, change impact, review and audit.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
SEED = Path(__file__).resolve().parent.parent / "seed"


def _system(db: Session, user: CurrentUser, key: str) -> System:
    s = db.scalar(select(System).where(System.key == key, System.tenant_id == user.tenant_id))
    if not s:
        raise HTTPException(404, f"No system {key} in your tenant.")
    return s


def _finding(db: Session, user: CurrentUser, key: str) -> Finding:
    f = db.scalar(select(Finding).where(Finding.key == key, Finding.tenant_id == user.tenant_id))
    if not f:
        raise HTTPException(404, f"No finding {key} in your tenant.")
    return f


# ---------------------------------------------------------------- basics
@app.get("/health")
def health():
    s = get_settings()
    return {"status": "ok", "llm_mode": s.llm_mode, "auth_mode": s.auth_mode, "residency": s.data_residency_region,
            "demo_gate": bool(s.demo_write_password), "demo_readonly_role": s.demo_readonly_role,
            "demo_contact": s.demo_contact_email}


class DemoUnlockIn(BaseModel):
    password: str = Field(description="The demo write password")


@app.post("/demo-unlock")
def demo_unlock(body: DemoUnlockIn):
    """Check the demo password so the web app can tell the visitor before it switches role.

    Every request is checked again in get_user, so this endpoint only decides what the
    interface shows; it does not by itself grant anything.
    """
    import secrets as _secrets
    s = get_settings()
    if not s.demo_write_password:
        return {"ok": True, "note": "No password is set on this server."}
    if not _secrets.compare_digest(body.password, s.demo_write_password):
        raise HTTPException(401, f"That password is not right. To get write access to the demo, "
                                 f"contact {s.demo_contact_email}.")
    return {"ok": True}


@app.get("/me")
def me(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    t = db.get(Tenant, user.tenant_id)
    from .security import PERMISSIONS
    return {"username": user.username, "name": user.display_name, "role": user.role, "role_name": user.role_name,
            "tenant": {"key": t.key, "name_en": t.name_en, "name_fr": t.name_fr}, "language": user.language,
            "permissions": sorted(a for a, roles in PERMISSIONS.items() if user.role in roles)}


@app.get("/dashboard")
def dashboard(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return views.dashboard(db, user.tenant_id)


# ---------------------------------------------------------------- registry
class SystemIn(BaseModel):
    name: str
    owner: str = ""
    intent: str = ""
    status: str = "Design"
    funding: str = ""
    client: str = ""
    objectives: str = ""
    vendor: str = ""
    group: str = ""
    genai: bool = False
    perf_metric: str = "accuracy"
    perf_threshold: float = 0.85
    fair_metric: str = "fairness_ratio"
    aia: dict = Field(description="AIA results JSON exported from the AIA tool")


@app.get("/systems")
def list_systems(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return views.dashboard(db, user.tenant_id)["systems"]


@app.post("/systems", status_code=201)
def create_system(body: SystemIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("system.register")
    try:
        s, key, changes = registry.register(db, user, body.model_dump(exclude={"aia"}), body.aia)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return {"system": s.key, "connector_key": key, "note": "Store the connector key now; it is shown only once.",
            "assessed": len(changes)}


@app.get("/systems/{key}")
def get_system(key: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    s = _system(db, user, key)
    fs = list(db.scalars(select(Finding).where(Finding.system_id == s.id)))
    evs = db.scalars(select(Evidence).where(Evidence.system_id == s.id).order_by(Evidence.id))
    return {**views.system_dict(s, fs),
            "findings": [views.finding_dict(f, user.language) for f in fs if not f.retired],
            "evidence": [{"key": e.key, "control": e.control_key, "title": e.title, "ref": e.ref, "sha256": e.sha256,
                          "languages": e.languages, "provided_by": e.provided_by, "role": e.provided_role,
                          "authorized": e.authorized, "at": e.created_at.isoformat()} for e in evs],
            "metrics": monitoring.series(db, s)}


@app.post("/systems/{key}/aia")
def import_aia(key: str, aia: dict, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("system.edit")
    s = _system(db, user, key)
    try:
        changes = registry.update_aia(db, user, s, aia)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return {"changes": changes}


@app.post("/systems/{key}/reassess")
def reassess_system(key: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("reassess.run")
    _system(db, user, key)
    ch = engine.reassess(db, user.tenant_id, "Manual reassessment", system_keys=[key])
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Reassessment run", key, f"{len(ch)} results changed")
    db.commit()
    return {"changes": ch}


# ---------------------------------------------------------------- evidence
class EvidenceIn(BaseModel):
    control: str
    title: str
    ref: str = Field(description="Link to the document in the records system")
    languages: list[str] = ["en"]
    excerpt: str = Field("", description="Text the judge may read. It is sanitized before any LLM call.")
    content_sha256: str = Field("", description="Hash of the source file, if the caller computed it")


@app.post("/systems/{key}/evidence", status_code=201)
def add_evidence(key: str, body: EvidenceIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("evidence.submit")
    s = _system(db, user, key)
    if not db.scalar(select(Control).where(Control.key == body.control)):
        raise HTTPException(422, f"Unknown control {body.control}.")
    sha = body.content_sha256 or hashlib.sha256((body.ref + body.title + body.excerpt).encode()).hexdigest()
    authorized = user.role == "owner"
    e = Evidence(tenant_id=user.tenant_id, key=audit.next_key(db, "EV", 880), system_id=s.id, control_key=body.control,
                 title=body.title, ref=body.ref, sha256=sha, languages=body.languages, excerpt=body.excerpt,
                 provided_by=user.display_name, provided_role=user.role_name, authorized=authorized)
    db.add(e)
    db.flush()
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Evidence submitted", e.key,
                 f"{s.key} {body.control} sha256 {sha[:12]}")
    ch = engine.reassess(db, user.tenant_id, f"New evidence {e.key}", system_keys=[s.key], control_keys=[body.control])
    db.commit()
    return {"evidence": e.key, "sha256": sha, "changes": ch}


# ---------------------------------------------------------------- connector ingest (machine-to-machine)
class MetricIn(BaseModel):
    kind: str = Field(description="perf or fair")
    name: str
    period: str
    value: float
    model_version: str = ""


@app.post("/ingest/{system_key}/metrics")
def ingest_metric(system_key: str, body: MetricIn, x_connector_key: str = Header(...), db: Session = Depends(get_session)):
    s = db.scalar(select(System).where(System.key == system_key))
    if not s or not registry.check_connector(s, x_connector_key):
        raise HTTPException(401, "Unknown system or bad connector key.")
    try:
        out = monitoring.ingest(db, s, body.kind, body.name, body.period, body.value, body.model_version)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return out


class EventIn(BaseModel):
    type: str = Field(description="model_deployed, status_changed or metadata_changed")
    data: dict = {}


@app.post("/ingest/{system_key}/events")
def ingest_event(system_key: str, body: EventIn, x_connector_key: str = Header(...), db: Session = Depends(get_session)):
    s = db.scalar(select(System).where(System.key == system_key))
    if not s or not registry.check_connector(s, x_connector_key):
        raise HTTPException(401, "Unknown system or bad connector key.")
    allowed = {"status", "vendor", "objectives"}
    for k, v in body.data.items():
        if k in allowed:
            setattr(s, k, v)
    audit.append(db, s.tenant_id, f"Connector {s.key}", "System process", f"Event {body.type}", s.key, str(body.data)[:300])
    ch = engine.reassess(db, s.tenant_id, f"Event {body.type}", system_keys=[s.key]) if body.type == "model_deployed" else []
    db.commit()
    return {"accepted": True, "changes": ch}


# ---------------------------------------------------------------- frameworks and intake
@app.get("/frameworks")
def frameworks(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return [{"code": f.code, "name_en": f.name_en, "name_fr": f.name_fr, "kind": f.kind} for f in db.scalars(select(Framework))]


@app.get("/requirements")
def requirements(include_retired: bool = True, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    q = select(Requirement).where(Requirement.status.in_(["active", "retired"] if include_retired else ["active"]))
    out = []
    for r in db.scalars(q.order_by(Requirement.key, Requirement.version)):
        out.append({"key": r.key, "version": r.version, "framework": r.framework.code, "status": r.status, "clause": r.clause_ref,
                    "title_en": r.title_en, "title_fr": r.title_fr, "text": r.text, "text_fr": r.text_fr,
                    "min_level": r.min_level, "genai_only": r.genai_only,
                    "criteria": r.criteria, "approved_by": r.approved_by,
                    "controls": [c.key for c in db.scalars(select(Control).where(Control.requirement_key == r.key))]})
    return out


@app.get("/controls")
def controls(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return [{"key": c.key, "requirement": c.requirement_key, "type": c.type, "title_en": c.title_en, "title_fr": c.title_fr,
             "rubric": c.rubric} for c in db.scalars(select(Control))]


class SourceIn(BaseModel):
    framework: str
    version: str
    text: str = ""
    official: str | None = Field(None, description="Load a bundled official DADM version instead of text, e.g. '2025'.")


@app.get("/intake/official")
def official_versions(user: CurrentUser = Depends(get_user)):
    """Official DADM texts bundled with the platform (TBS XML), oldest first."""
    return official.dadm_versions()


@app.post("/intake/sources", status_code=201)
def receive_source(body: SourceIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("framework.manage")
    text, kw = body.text, {}
    try:
        if body.framework == "DADM" and body.official:
            p = official.dadm(body.official)
            text, kw = p["text"], p["kwargs"]
        elif body.framework == "DADM":
            kw = official.dadm_latest_keys()
        if not text.strip():
            raise ValueError("Give the policy text or an official version.")
        out = intake.receive(db, user, body.framework, body.version, text, **kw)
    except (ValueError, PrivacyBlocked) as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return out


@app.get("/intake/sources")
def sources(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return [{"id": s.id, "framework": db.get(Framework, s.framework_id).code, "version": s.version, "status": s.status,
             "sha256": s.sha256, "at": s.created_at.isoformat(), "drafts": intake.drafts_for(db, s.id)}
            for s in db.scalars(select(SourceVersion).order_by(SourceVersion.id.desc()))]


class ApproveIn(BaseModel):
    edits: dict[int, dict] = {}
    reject: list[int] = []


@app.post("/intake/sources/{sid}/approve")
def approve_source(sid: int, body: ApproveIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("framework.manage")
    if not db.get(SourceVersion, sid):
        raise HTTPException(404, "No such source version.")
    out = intake.approve(db, user, sid, edits=body.edits, reject=body.reject)
    db.commit()
    return out


@app.get("/impact")
def impact_runs(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return [{"id": r.id, "trigger": r.trigger, "report": r.report, "reassessed": r.reassessed, "result": r.result,
             "at": r.at.isoformat()} for r in db.scalars(select(ImpactRun).where(ImpactRun.tenant_id == user.tenant_id).order_by(ImpactRun.id.desc()))]


@app.post("/impact/{rid}/reassess")
def impact_reassess(rid: int, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("reassess.run")
    run = db.get(ImpactRun, rid)
    if not run or run.tenant_id != user.tenant_id:
        raise HTTPException(404, "No such impact run.")
    ch = impact.run_reassessment(db, user, run)
    db.commit()
    return {"changes": ch}


# ---------------------------------------------------------------- findings and review
@app.get("/findings")
def findings(system: str | None = None, state: str | None = None, user: CurrentUser = Depends(get_user),
             db: Session = Depends(get_session)):
    q = select(Finding).where(Finding.tenant_id == user.tenant_id, Finding.retired.is_(False))
    if system:
        q = q.where(Finding.system_id == _system(db, user, system).id)
    if state:
        q = q.where(Finding.state == state)
    return [views.finding_dict(f, user.language) for f in db.scalars(q.order_by(Finding.key))]


@app.get("/findings/{key}/trace")
def trace(key: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return views.trace(db, _finding(db, user, key))


@app.get("/review/queue")
def review_queue(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    fs = db.scalars(select(Finding).where(Finding.tenant_id == user.tenant_id))
    return [views.finding_dict(f, user.language) for f in fs if engine.needs_review(f)]


class DecisionIn(BaseModel):
    to_state: str = Field(pattern="^(met|partial|notmet|na|unable)$")
    note: str = ""


@app.post("/findings/{key}/decision")
def decide(key: str, body: DecisionIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("finding.review")
    f = _finding(db, user, key)
    providers = {e.provided_by for e in db.scalars(select(Evidence).where(Evidence.key.in_(f.evidence_keys or ["-"])))}
    if user.display_name in providers:
        raise HTTPException(403, "Separation of duties: you provided evidence for this finding, so you cannot review it.")
    before = f.state
    db.add(Decision(finding_id=f.id, by=user.display_name, role=user.role_name, from_state=before, to_state=body.to_state, note=body.note))
    from .models import FindingHistory
    db.add(FindingHistory(finding_id=f.id, state=body.to_state, confidence=None, requirement_id=f.requirement_id,
                          reason=f"Reviewer decision by {user.display_name}" + (f": {body.note}" if body.note else "")))
    f.state, f.reviewed = body.to_state, True
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Finding reviewed", key,
                 f"{before} to {body.to_state}" + (f"; {body.note}" if body.note else ""))
    if body.to_state != before:
        tickets.on_finding_change(db, f, before)
    db.commit()
    return views.finding_dict(f, user.language)


class ExceptionIn(BaseModel):
    days: int = Field(14, ge=1, le=90)
    condition: str


@app.post("/findings/{key}/exception")
def grant_exception(key: str, body: ExceptionIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("exception.grant")
    f = _finding(db, user, key)
    until = datetime.now(timezone.utc) + timedelta(days=body.days)
    x = PolicyException(key=audit.next_key(db, "EXC", 10), finding_id=f.id, until=until, condition=body.condition,
                        approved_by=user.display_name)
    db.add(x)
    f.reviewed = True
    tickets.hold_for_exception(db, f, until)
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Exception granted", x.key,
                 f"{key} until {until.date()}: {body.condition}")
    db.commit()
    return {"exception": x.key, "until": until.isoformat()}


# ---------------------------------------------------------------- tickets, alerts
@app.get("/tickets")
def list_tickets(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    out = []
    for t in db.scalars(select(Ticket).where(Ticket.tenant_id == user.tenant_id).order_by(Ticket.id.desc())):
        f = db.get(Finding, t.finding_id)
        out.append({"key": t.key, "external_id": t.external_id, "finding": f.key, "system": f.system.key, "title": t.title,
                    "severity": t.severity, "status": t.status, "assignee": t.assignee, "due": t.due.isoformat(),
                    "reopen_count": t.reopen_count, "escalation_level": t.escalation_level, "created_at": t.created_at.isoformat()})
    return out


@app.post("/tickets/escalate")
def escalate_tickets(body: dict | None = None, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    """Escalate overdue tickets. Run on a schedule (for example hourly); `now` is for tests and replays."""
    user.require("reassess.run")
    now = datetime.fromisoformat(body["now"]) if body and body.get("now") else None
    done = tickets.escalate_overdue(db, user.tenant_id, now)
    db.commit()
    return [{"key": t.key, "escalation_level": t.escalation_level, "severity": t.severity, "due": t.due.isoformat()} for t in done]


@app.post("/tickets/{key}/resolve")
def resolve_ticket(key: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("ticket.resolve")
    t = db.scalar(select(Ticket).where(Ticket.key == key, Ticket.tenant_id == user.tenant_id))
    if not t:
        raise HTTPException(404, "No such ticket.")
    t.status = "resolved"
    f = db.get(Finding, t.finding_id)
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Ticket marked resolved", key, "")
    engine.reassess(db, user.tenant_id, f"Check after ticket {key} resolved", system_keys=[f.system.key], control_keys=[f.control_key])
    db.refresh(f)
    if f.state in ("met", "na"):
        tickets.close_all(db, f, f"is now {f.state}", f"est maintenant {f.state}")
    else:
        t.status, t.reopen_count = "open", t.reopen_count + 1
        audit.append(db, user.tenant_id, "Platform", "System process", "Ticket re-opened", key,
                     f"Control still {f.state} after the owner marked it resolved")
    db.commit()
    return {"ticket": key, "status": t.status, "finding_state": f.state}


@app.get("/alerts")
def alerts(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return [{"severity": a.severity, "en": a.text_en, "fr": a.text_fr, "channel": a.channel, "delivered": a.delivered,
             "at": a.at.isoformat()} for a in db.scalars(select(Alert).where(Alert.tenant_id == user.tenant_id).order_by(Alert.id.desc()))]


# ---------------------------------------------------------------- monitoring, graph, audit, register, privacy
@app.get("/systems/{key}/metrics")
def metrics(key: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return monitoring.series(db, _system(db, user, key))


@app.get("/graph")
def graph(system: str | None = None, evidence: bool = False, na: bool = False, retired: bool = False,
          user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return views.graph(db, user.tenant_id, system, evidence, na, retired)


@app.get("/audit")
def audit_log(limit: int = 200, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("audit.read")
    q = select(AuditEntry).where(AuditEntry.tenant_id == user.tenant_id).order_by(AuditEntry.seq.desc()).limit(limit)
    return [{"seq": e.seq, "at": e.at, "actor": e.actor, "role": e.role, "action": e.action, "target": e.target,
             "detail": e.detail, "hash": e.hash, "prev_hash": e.prev_hash} for e in db.scalars(q)]


@app.get("/audit/verify")
def audit_verify(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    user.require("audit.read")
    out = audit.verify(db, user.tenant_id)
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Audit chain verified", "audit_log",
                 "intact" if out["intact"] else f"broken at {out['broken_at']}")
    db.commit()
    return out


@app.get("/register/export")
def register_export(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    """Records ready for the GC AI Register, using its published column names."""
    t = db.get(Tenant, user.tenant_id)
    return {"fields": views.REGISTER_FIELDS, "records": views.register_export(db, user.tenant_id, t.name_en)}


# ---------------------------------------------------------------- AI model choice
class ModelIn(BaseModel):
    model: str = Field(description="A key from llm-models.yaml, for example 8b, qwen14b, qwen32b, llama70b")


@app.get("/llm")
def llm_models(check: bool = False, user: CurrentUser = Depends(get_user)):
    """Models the platform can use and the one in use. check=true also tests whether each server answers."""
    s = get_settings()
    cur = llm.models.current_key()
    out = []
    for k in llm.models.keys():
        m = llm.models.resolve(k)
        if k == "custom" and s.llm_preset != "custom":
            continue
        item = {k2: m.get(k2) for k2 in ("key", "name", "model", "base_url", "gpus", "gated", "note",
                                         "hosted", "max_classification")}
        # A preset without its own ceiling inherits the one the endpoint is approved for.
        item["max_classification"] = item["max_classification"] or s.llm_max_classification
        item["hosted"] = bool(item["hosted"])
        item["selected"] = k == cur
        if check and s.llm_mode != "mock":
            item["reachable"], item["reachable_why"] = llm.models.status(m)
        out.append(item)
    return {"mode": s.llm_mode, "selected": cur, "fixed_by_environment": bool(s.llm_preset), "models": out}


@app.post("/llm")
def choose_llm_model(body: ModelIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    """Platform admin picks the model for every department. Audited in each tenant's log."""
    user.require("settings.manage")
    if get_settings().llm_preset:
        raise HTTPException(409, "The model is fixed by AIGOV_LLM_PRESET on the server. Remove it to choose here.")
    try:
        before = llm.models.current_key()
        m = llm.models.select(db, body.model, user.display_name)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    for t in db.scalars(select(Tenant)):
        audit.append(db, t.id, user.display_name, user.role_name, "AI model changed", "llm",
                     f"{before} to {body.model} ({m['model']}). Assessments after this point name the new model.")
    db.commit()
    warn = None if get_settings().llm_mode == "mock" or llm.models.reachable(m) else \
        f"No server answers at {m['base_url']} yet. Start it with: scripts/serve-model.sh {body.model}"
    return {"selected": body.model, "model": m["model"], "warning": warn}


# ---------------------------------------------------------------- operating parameters
class ParameterIn(BaseModel):
    key: str = Field(description="For example fairness.min_ratio")
    value: float
    source: str = Field(description="Where the value comes from: policy, standard or decision record")
    system: str = ""


@app.get("/parameters")
def list_parameters(include_retired: bool = False, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    q = select(OperatingParameter).where(OperatingParameter.tenant_id == user.tenant_id)
    if not include_retired:
        q = q.where(OperatingParameter.status == "active")
    return {"known": params.KNOWN, "items": [params.as_dict(p) for p in db.scalars(q.order_by(OperatingParameter.id))]}


@app.post("/parameters", status_code=201)
def set_parameter(body: ParameterIn, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    """Set a department value the policy leaves open. Approvers only; audited; metric controls are reassessed."""
    user.require("parameter.set")
    try:
        p, ch = params.set_value(db, user, body.key, body.value, body.source, body.system)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return {"parameter": params.as_dict(p), "changes": ch}


# ---------------------------------------------------------------- public GC AI Register (real data)
@app.get("/gc-register")
def gc_register(q: str = "", org: str = "", status: str = "", screening: str = "", personal_info: str = "",
                limit: int = 50, offset: int = 0, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    """Search the public GC AI Register (Open Government Portal). Shared, read-only, the same for every tenant."""
    qry = select(RegisterEntry)
    if q:
        like = f"%{q.lower()}%"
        qry = qry.where(or_(func.lower(RegisterEntry.name_en).like(like), func.lower(RegisterEntry.register_id).like(like)))
    if org:
        qry = qry.where(RegisterEntry.organization.like(f"%{org}%"))
    if status:
        qry = qry.where(RegisterEntry.status_en.like(f"{status}%"))
    if screening:
        qry = qry.where(RegisterEntry.screening == screening)
    if personal_info:
        qry = qry.where(RegisterEntry.personal_info == personal_info.upper())
    rows = list(db.scalars(qry.order_by(RegisterEntry.register_id)))
    mine = {s.key for s in db.scalars(select(System).where(System.tenant_id == user.tenant_id))}
    return {"total": len(rows), "source": rows[0].source if rows else "",
            "items": [views.register_entry(e, mine) for e in rows[offset:offset + max(1, min(limit, 500))]]}


@app.get("/gc-register/summary")
def gc_register_summary(user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    return views.register_summary(list(db.scalars(select(RegisterEntry))))


@app.get("/gc-register/{rid}")
def gc_register_entry(rid: str, user: CurrentUser = Depends(get_user), db: Session = Depends(get_session)):
    e = db.scalar(select(RegisterEntry).where(RegisterEntry.register_id == rid))
    if not e:
        raise HTTPException(404, "No such register entry.")
    mine = {s.key for s in db.scalars(select(System).where(System.tenant_id == user.tenant_id))}
    return {**views.register_entry(e, mine), "row": e.row}


class PreviewIn(BaseModel):
    text: str


@app.post("/privacy/preview")
def privacy_preview(body: PreviewIn, user: CurrentUser = Depends(get_user)):
    """Show exactly what the model would receive. Values are never returned, only tokens and counts."""
    user.require("privacy.preview")
    g = engine.gateway_for(user.tenant_key).guard
    try:
        r = g.sanitize(body.text)
    except PrivacyBlocked as e:
        return {"blocked": True, "reason": str(e)}
    return {"blocked": False, "sanitized": r.text, "counts": r.counts, "classification": r.classification}
