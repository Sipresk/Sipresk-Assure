"""Data model. The governance graph is stored as relational tables with explicit links.

Graph nodes: Framework, SourceVersion, Requirement (one row per version), Control, System,
Evidence, Finding, Decision, PolicyException, Ticket. Edges are the foreign keys and the
RequirementControl link table. Traversals use plain SQL joins (see services/graph.py and
services/impact.py), so one PostgreSQL database holds everything.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name_en: Mapped[str] = mapped_column(String(200))
    name_fr: Mapped[str] = mapped_column(String(200))
    data_residency: Mapped[str] = mapped_column(String(40), default="ca-central")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))  # owner, reviewer, admin, approver, auditor, platform_admin
    language: Mapped[str] = mapped_column(String(2), default="en")


class Framework(Base):
    __tablename__ = "frameworks"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name_en: Mapped[str] = mapped_column(String(200))
    name_fr: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40), default="core")  # core or extension


class SourceVersion(Base):
    """An immutable copy of one version of a policy text."""
    __tablename__ = "source_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    framework_id: Mapped[int] = mapped_column(ForeignKey("frameworks.id"))
    version: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="received")  # received, approved, superseded
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("framework_id", "version"),)


class Requirement(Base):
    """One version of one requirement. Old versions are kept, never overwritten."""
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(primary_key=True)
    framework_id: Mapped[int] = mapped_column(ForeignKey("frameworks.id"))
    key: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active")  # draft, active, retired, rejected
    clause_ref: Mapped[str] = mapped_column(String(80), default="")
    title_en: Mapped[str] = mapped_column(String(300))
    title_fr: Mapped[str] = mapped_column(String(300), default="")
    text: Mapped[str] = mapped_column(Text, default="")  # clause text of this version
    text_fr: Mapped[str] = mapped_column(Text, default="")  # French clause text, when the French source is loaded
    min_level: Mapped[int] = mapped_column(Integer, default=1)
    genai_only: Mapped[bool] = mapped_column(Boolean, default=False)
    criteria: Mapped[dict] = mapped_column(JSON, default=dict)
    source_version_id: Mapped[int | None] = mapped_column(ForeignKey("source_versions.id"), nullable=True)
    change_kind: Mapped[str] = mapped_column(String(20), default="")  # added, modified, retired, unchanged
    draft_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    draft_rationale: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str] = mapped_column(String(120), default="")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    framework: Mapped[Framework] = relationship()
    __table_args__ = (UniqueConstraint("key", "version"),)


class Control(Base):
    __tablename__ = "controls"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    requirement_key: Mapped[str] = mapped_column(String(60), index=True)
    title_en: Mapped[str] = mapped_column(String(300))
    title_fr: Mapped[str] = mapped_column(String(300), default="")
    type: Mapped[str] = mapped_column(String(20))  # doc, metric, aia, auto
    metric: Mapped[str] = mapped_column(String(40), default="")  # perf or fair, for metric controls
    rubric: Mapped[str] = mapped_column(Text, default="")  # what an evidence judge must look for


class System(Base):
    __tablename__ = "systems"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(200))
    intent: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="Design")
    funding: Mapped[str] = mapped_column(String(120), default="")
    client: Mapped[str] = mapped_column(String(120), default="")
    objectives: Mapped[str] = mapped_column(Text, default="")
    vendor: Mapped[str] = mapped_column(String(200), default="")
    group: Mapped[str] = mapped_column(String(120), default="")
    genai: Mapped[bool] = mapped_column(Boolean, default=False)
    aia_id: Mapped[str] = mapped_column(String(60), default="")
    impact_level: Mapped[int] = mapped_column(Integer, default=1)
    aia_published: Mapped[bool] = mapped_column(Boolean, default=False)
    perf_metric: Mapped[str] = mapped_column(String(80), default="accuracy")
    perf_threshold: Mapped[float] = mapped_column(Float, default=0.85)
    fair_metric: Mapped[str] = mapped_column(String(80), default="disparate_impact_ratio")
    needs_reassessment: Mapped[bool] = mapped_column(Boolean, default=False)
    connector_key_hash: Mapped[str] = mapped_column(String(64), default="")
    register: Mapped[dict] = mapped_column(JSON, default=dict)  # GC AI Register fields, when known
    aia: Mapped[dict] = mapped_column(JSON, default=dict)  # AIA source, published and recomputed scores
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Evidence(Base):
    """A reference to proof held in a source system. The file is not copied; its hash is kept."""
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"), index=True)
    control_key: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(300))
    ref: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64))
    languages: Mapped[list] = mapped_column(JSON, default=list)
    excerpt: Mapped[str] = mapped_column(Text, default="")  # text the judge may read (sanitized before any LLM call)
    provided_by: Mapped[str] = mapped_column(String(120))
    provided_role: Mapped[str] = mapped_column(String(40))
    authorized: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MetricPoint(Base):
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # perf or fair
    name: Mapped[str] = mapped_column(String(80))
    period: Mapped[str] = mapped_column(String(20))
    value: Mapped[float] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(40), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Finding(Base):
    __tablename__ = "findings"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(20), unique=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"), index=True)
    control_key: Mapped[str] = mapped_column(String(60), index=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirements.id"))
    state: Mapped[str] = mapped_column(String(20))  # met, partial, notmet, na, unable
    engine_state: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)
    explanation_en: Mapped[str] = mapped_column(Text)
    explanation_fr: Mapped[str] = mapped_column(Text, default="")
    evidence_keys: Mapped[list] = mapped_column(JSON, default=list)
    metric_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    engine_version: Mapped[str] = mapped_column(String(40))
    model_version: Mapped[str] = mapped_column(String(120), default="")
    prompt_version: Mapped[str] = mapped_column(String(40), default="")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    retired: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    system: Mapped[System] = relationship()
    requirement: Mapped[Requirement] = relationship()
    __table_args__ = (UniqueConstraint("system_id", "control_key"),)


class FindingHistory(Base):
    __tablename__ = "finding_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    state: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    requirement_id: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    by: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    from_state: Mapped[str] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicyException(Base):
    __tablename__ = "exceptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(20), unique=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    condition: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(30), unique=True)
    external_id: Mapped[str] = mapped_column(String(60), default="")
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, on_hold, resolved, closed
    assignee: Mapped[str] = mapped_column(String(200))
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_count: Mapped[int] = mapped_column(Integer, default=0)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    text_en: Mapped[str] = mapped_column(Text)
    text_fr: Mapped[str] = mapped_column(Text, default="")
    channel: Mapped[str] = mapped_column(String(60))
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ImpactRun(Base):
    __tablename__ = "impact_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(200))
    report: Mapped[dict] = mapped_column(JSON)
    reassessed: Mapped[bool] = mapped_column(Boolean, default=False)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEntry(Base):
    """Append-only. Each row stores the hash of the row before it (per tenant)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    at: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(120))
    target: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text, default="")
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("tenant_id", "seq"),)


class Counter(Base):
    __tablename__ = "counters"
    name: Mapped[str] = mapped_column(String(20), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class RegisterEntry(Base):
    """One row of the public GC AI Register (Open Government Portal). Shared by all tenants; read-only."""
    __tablename__ = "gc_register"
    id: Mapped[int] = mapped_column(primary_key=True)
    register_id: Mapped[str] = mapped_column(String(60), unique=True)
    organization: Mapped[str] = mapped_column(String(300), default="", index=True)
    name_en: Mapped[str] = mapped_column(Text, default="")
    status_en: Mapped[str] = mapped_column(String(60), default="")
    personal_info: Mapped[str] = mapped_column(String(4), default="")
    primary_users: Mapped[str] = mapped_column(String(80), default="")
    screening: Mapped[str] = mapped_column(String(40), default="")
    row: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(200), default="")
    linked_system: Mapped[str] = mapped_column(String(40), default="")


class OperatingParameter(Base):
    """A value a department sets because the policy leaves it open (for example a fairness threshold).
    Versioned like requirements: a change retires the old row. Each row cites where the value comes from."""
    __tablename__ = "operating_parameters"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    system_key: Mapped[str] = mapped_column(String(40), default="")  # empty = whole department
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(Text, default="")
    set_by: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active, retired
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PlatformSetting(Base):
    """Platform-wide settings changed at run time (for example the AI model in use)."""
    __tablename__ = "platform_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(String(300), default="")
    changed_by: Mapped[str] = mapped_column(String(120), default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
