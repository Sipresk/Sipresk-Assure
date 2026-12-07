"""Risk monitoring (FR-18 to FR-21). Metric feeds arrive from connectors; breaches trigger reassessment."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Control, MetricPoint, System
from . import audit, engine, tickets


def threshold_for(db: Session, sys: System, kind: str) -> float | None:
    """Same order as the engine: policy text, then the department parameter. None when nobody set one."""
    if kind == "perf":
        return sys.perf_threshold
    req = engine.active_requirement(db, "R-MONITOR")
    if req and req.criteria.get("threshold") is not None:
        return float(req.criteria["threshold"])
    from . import params
    p = params.get(db, sys.tenant_id, "fairness.min_ratio", sys.key)
    return p.value if p else None


def ingest(db: Session, sys: System, kind: str, name: str, period: str, value: float, model_version: str = "") -> dict:
    if kind not in ("perf", "fair"):
        raise ValueError("kind must be perf or fair")
    prev = engine.latest_metric(db, sys, kind)
    db.add(MetricPoint(system_id=sys.id, kind=kind, name=name, period=period, value=float(value), model_version=model_version))
    db.flush()
    thr = threshold_for(db, sys, kind)
    breach = thr is not None and value < thr
    newly = breach and not (prev and prev.value < thr)
    audit.append(db, sys.tenant_id, f"Connector {sys.key}", "System process", "Metric received", sys.key,
                 f"{name} {period} = {value:.3f} (threshold {'not set' if thr is None else f'{thr:.2f}'}){' BREACH' if breach else ''}")
    if newly:
        tickets.alert(db, sys.tenant_id, "High", f"{sys.key} {sys.name}: {name} {value:.2f} is below {thr:.2f} in {period}.",
                      f"{sys.key} {sys.name} : {name} {value:.2f} est sous {thr:.2f} pour {period}.")
    ctl_keys = [c.key for c in db.scalars(select(Control).where(Control.type == "metric", Control.metric == kind))]
    changes = engine.reassess(db, sys.tenant_id, f"Metric {name} {period}", system_keys=[sys.key], control_keys=ctl_keys)
    return {"breach": breach, "threshold": thr, "changes": changes}


def series(db: Session, sys: System) -> dict:
    out = {"perf": [], "fair": []}
    for m in db.scalars(select(MetricPoint).where(MetricPoint.system_id == sys.id).order_by(MetricPoint.received_at, MetricPoint.id)):
        out[m.kind].append({"period": m.period, "value": m.value, "name": m.name, "model_version": m.model_version})
    return {**out, "thresholds": {"perf": threshold_for(db, sys, "perf"), "fair": threshold_for(db, sys, "fair")}}
