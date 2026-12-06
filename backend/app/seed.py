"""Load the pilot catalogue and fake demo data. Run: python -m app.seed [--reset]"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import yaml
from sqlalchemy import select

from .db import Base, create_all, get_engine, new_session
from .models import Control, Evidence, Framework, MetricPoint, Requirement, System, Tenant, User
from .security import CurrentUser
from .services import audit, engine, intake

SEED = Path(__file__).resolve().parent.parent / "seed"


def load_yaml(name: str) -> dict:
    return yaml.safe_load((SEED / name).read_text(encoding="utf-8"))


def dev_connector_key(system_key: str) -> str:
    """Fixed connector keys for the demo test systems. Never use in a real deployment."""
    return f"dev-connector-{system_key.lower()}"


def seed(reset: bool = False) -> None:
    if reset:
        Base.metadata.drop_all(get_engine())
    create_all()
    db = new_session()
    if db.scalar(select(Tenant)):
        print("Database already seeded.")
        return
    cat, demo = load_yaml("catalog.yaml"), load_yaml("demo.yaml")
    tenants = {}
    for t in demo["tenants"]:
        tenants[t["key"]] = Tenant(**t)
        db.add(tenants[t["key"]])
    db.flush()
    for u in demo["users"]:
        db.add(User(tenant_id=tenants[u["tenant"]].id, username=u["username"], display_name=u["display_name"],
                    role=u["role"], language=u.get("language", "en")))
    fws = {}
    for f in cat["frameworks"]:
        fws[f["code"]] = Framework(**f)
        db.add(fws[f["code"]])
    db.flush()
    for r in cat["fixed_requirements"]:
        db.add(Requirement(framework_id=fws[r["fw"]].id, key=r["key"], version=1, status="active", clause_ref=r["clause_ref"],
                           title_en=r["title_en"], title_fr=r["title_fr"], min_level=r["min_level"], criteria={},
                           change_kind="added", approved_by="Seed"))
    for c in cat["controls"]:
        db.add(Control(key=c["key"], requirement_key=c["req"], type=c["type"], metric=c.get("metric", ""),
                       title_en=c["title_en"], title_fr=c.get("title_fr", ""), rubric=c.get("rubric", "")))
    db.flush()
    admin = db.scalar(select(User).where(User.username == "admin"))
    ssc = tenants["ssc"]
    ctx = CurrentUser(admin.id, admin.username, admin.display_name, admin.role, ssc.id, ssc.key)
    text = (SEED / cat["dadm_source"]).read_text(encoding="utf-8")
    intake.receive(db, ctx, "DADM", "v2", text, clause_keys=cat["clause_keys"], auto_approve=True)

    owners = {t: db.scalar(select(User).where(User.tenant_id == tenants[t].id, User.role == "owner")) for t in tenants}
    for s in demo["systems"]:
        t = s.pop("tenant")
        sysobj = System(tenant_id=tenants[t].id, **s,
                        connector_key_hash=hashlib.sha256(dev_connector_key(s["key"]).encode()).hexdigest())
        db.add(sysobj)
    db.flush()
    by_key = {s.key: s for s in db.scalars(select(System))}
    for e in demo["evidence"]:
        s = by_key[e["sys"]]
        ref = f"records://{s.key.lower()}/{e['ctl'].lower()}/{e['title'].lower().replace(' ', '-')[:40]}"
        o = owners["ssc"]
        db.add(Evidence(tenant_id=s.tenant_id, key=audit.next_key(db, "EV", 880), system_id=s.id, control_key=e["ctl"],
                        title=e["title"], ref=ref, sha256=hashlib.sha256((ref + e["title"] + e.get("excerpt", "")).encode()).hexdigest(),
                        languages=e["languages"], excerpt=e.get("excerpt", ""), provided_by=o.display_name, provided_role="System owner"))
    for key, m in demo["metrics"].items():
        s = by_key[key]
        for kind in ("perf", "fair"):
            name = s.perf_metric if kind == "perf" else s.fair_metric
            for i, v in enumerate(m[kind], start=1):
                db.add(MetricPoint(system_id=s.id, kind=kind, name=name, period=f"W{i:02d}", value=v, model_version="1.0"))
    db.flush()
    for t in tenants.values():
        audit.append(db, t.id, "Platform", "System process", "Demo data loaded", t.key, "Fake data for the pilot")
        engine.reassess(db, t.id, "Initial assessment")
        # initial findings that need no attention start as reviewed
        from .models import Finding
        for f in db.scalars(select(Finding).where(Finding.tenant_id == t.id)):
            if not engine.needs_review(f):
                f.reviewed = True
    db.commit()
    print("Seeded:", ", ".join(sorted(by_key)))


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
