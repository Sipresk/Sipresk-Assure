"""Change impact analysis (FR-01, FR-03, FR-12).

Walks the governance graph from what changed (requirement versions or a breached metric) to every
dependent control, system and evidence item, marks the systems for reassessment, and stores the
report. A system counts as affected if the control applied to it under the old version, the new
version, or both.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Control, Evidence, ImpactRun, Requirement, System
from ..security import CurrentUser
from . import audit, engine


def analyze_requirements(db: Session, user: CurrentUser, changed_keys: list[str], before: dict[str, int],
                         trigger: str) -> ImpactRun:
    systems = list(db.scalars(select(System).where(System.tenant_id == user.tenant_id)))
    paths, affected, ctl_keys, ev_total = [], set(), set(), 0
    for key in changed_keys:
        old = db.get(Requirement, before[key]) if key in before else None
        new = engine.active_requirement(db, key)
        for ctl in db.scalars(select(Control).where(Control.requirement_key == key)):
            ctl_keys.add(ctl.key)
            for s in systems:
                was = bool(old and engine.applies(old, s))
                now = bool(new and engine.applies(new, s))
                if not (was or now):
                    continue
                n = db.scalar(select(func.count()).select_from(Evidence)
                              .where(Evidence.system_id == s.id, Evidence.control_key == ctl.key)) or 0
                ev_total += n
                affected.add(s.key)
                how = "still applies" if was and now else ("now applies" if now else "no longer applies")
                paths.append({"requirement": key, "from_version": old.version if old else None,
                              "to_version": new.version if new else None, "control": ctl.key, "system": s.key,
                              "status": how, "evidence": n})
    for s in systems:
        if s.key in affected:
            s.needs_reassessment = True
    report = {"changed_requirements": changed_keys, "controls": sorted(ctl_keys), "systems": sorted(affected),
              "evidence_items": ev_total, "paths": paths}
    run = ImpactRun(tenant_id=user.tenant_id, trigger=trigger, report=report)
    db.add(run)
    db.flush()
    audit.append(db, user.tenant_id, "Platform", "System process", "Impact analysis", f"run {run.id}",
                 f"{len(changed_keys)} requirements, {len(ctl_keys)} controls, {len(affected)} systems, {ev_total} evidence")
    return run


def run_reassessment(db: Session, user: CurrentUser, run: ImpactRun) -> list[dict]:
    changes = engine.reassess(db, user.tenant_id, f"Reassessment after: {run.trigger}", system_keys=run.report["systems"])
    run.reassessed = True
    run.result = {"changes": changes}
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Reassessment run", f"impact run {run.id}",
                 f"{len(changes)} results changed")
    return changes
