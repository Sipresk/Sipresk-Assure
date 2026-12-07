"""Load the catalogue, the official sources and the demo data.

  python -m app.seed [--reset] [--policy 2019|2025]

By default the official DADM 2019 text is loaded, so the June 2025 amendment can be replayed as a
real policy change (Frameworks and intake page, or the evaluation harness). Use --policy 2025 to
start from the text in force today.
"""
from __future__ import annotations

import hashlib
import sys

import yaml
from sqlalchemy import select

from . import official
from .db import Base, create_all, get_engine, new_session
from .importers import ai_register, aia
from .models import (
    Control,
    Evidence,
    Finding,
    Framework,
    MetricPoint,
    RegisterEntry,
    Requirement,
    System,
    Tenant,
    User,
)
from .official import SEED
from .security import CurrentUser
from .services import audit, engine, intake

REGISTER_CSV = "official/gc-ai-register-2026-04.csv"
REGISTER_SOURCE = "open.canada.ca dataset fcbc0200-79ba-4fa4-94a6-00e32facea6b (GC AI Register MVP, 2026-04)"


def load_yaml(name: str) -> dict:
    return yaml.safe_load((SEED / name).read_text(encoding="utf-8"))


def dev_connector_key(system_key: str) -> str:
    """Fixed connector keys for the demo test systems. Never use in a real deployment."""
    return f"dev-connector-{system_key.lower()}"


def load_policy(db, ctx: CurrentUser, version: str, auto_approve: bool = True) -> dict:
    p = official.dadm(version)
    return intake.receive(db, ctx, "DADM", version, p["text"], auto_approve=auto_approve, **p["kwargs"])


def load_register(db) -> dict[str, RegisterEntry]:
    out = {}
    for row in ai_register.read(SEED / REGISTER_CSV):
        if not row["ai_register_id"] or row["ai_register_id"] in out:
            continue
        e = RegisterEntry(register_id=row["ai_register_id"], organization=row["government_organization"],
                          name_en=row["name_ai_system_en"], status_en=row["ai_system_status_en"],
                          personal_info=row["involves_personal_information"].upper(),
                          primary_users=row["ai_system_primary_users_en"], screening=ai_register.screening_hint(row),
                          row=row, source=REGISTER_SOURCE)
        db.add(e)
        out[e.register_id] = e
    db.flush()
    return out


def load_real_systems(db, tenant: Tenant, register: dict[str, RegisterEntry]) -> list[str]:
    spec = load_yaml("official/systems.yaml")
    keys = []
    for s in spec["systems"]:
        d = aia.load(SEED / "official" / s["aia_file"])
        info = aia.summary(d)
        reg = register.get(s.get("register_id", ""))
        sysobj = System(tenant_id=tenant.id, key=s["key"], name=s["name"], owner=f"{s['department']}, {info['branch']}",
                        intent=info["decision"][:600], status=s["status"], funding="", client=s["client"],
                        objectives=info["program"], vendor=s["vendor"], group=s["group"], genai=False,
                        aia_id=info["project_id"] or s.get("register_id", ""), impact_level=int(s["impact_level"]),
                        aia_published=True, perf_metric="", perf_threshold=0.0, fair_metric="",
                        register=dict(reg.row) if reg else {})
        db.add(sysobj)
        db.flush()
        if reg:
            reg.linked_system = sysobj.key
        src = s["aia_file"].split("/")[-1]
        items = [{"ctl": e["control"], "title": f"AIA answer {e['answer']}: {e['question']}",
                  "ref": f"aia://{src}#{e['field']}", "languages": ["en", "fr"], "excerpt": e["text"],
                  "provided_by": f"AIA results ({d['version']}), {s['department']}"} for e in aia.answers_to_evidence(d)]
        items += [{**e, "provided_by": f"Published record, {s['department']}"} for e in s.get("evidence", [])]
        for e in items:
            db.add(Evidence(tenant_id=tenant.id, key=audit.next_key(db, "EV", 880), system_id=sysobj.id,
                            control_key=e["ctl"], title=e["title"][:300], ref=e["ref"],
                            sha256=hashlib.sha256((d["_sha256"] + e["ref"] + e["excerpt"]).encode()).hexdigest(),
                            languages=e["languages"], excerpt=e["excerpt"], provided_by=e["provided_by"],
                            provided_role="Published source"))
        db.flush()
        audit.append(db, tenant.id, "Platform", "System process", "System loaded from published AIA", s["key"],
                     f"{src} sha256 {d['_sha256'][:12]}; level {s['impact_level']} from results PDF; register {s.get('register_id')}")
        keys.append(s["key"])
    return keys


def seed(reset: bool = False, policy: str = "2019") -> None:
    if reset:
        Base.metadata.drop_all(get_engine())
    create_all()
    db = new_session()
    if db.scalar(select(Tenant)):
        print("Database already seeded.")
        return
    cat, demo = official.catalog(), load_yaml("demo.yaml")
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
    for v in official.dadm_versions():
        load_policy(db, ctx, v["version"])
        if v["version"] == policy:
            break

    register = load_register(db)
    owners = {t: db.scalar(select(User).where(User.tenant_id == tenants[t].id, User.role == "owner")) for t in tenants}
    for s in demo["systems"]:
        t = s.pop("tenant")
        db.add(System(tenant_id=tenants[t].id, **s,
                      connector_key_hash=hashlib.sha256(dev_connector_key(s["key"]).encode()).hexdigest()))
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
    real = load_real_systems(db, tenants["goc"], register)
    for t in tenants.values():
        note = "Real published records" if t.key == "goc" else "Fake data for the pilot"
        audit.append(db, t.id, "Platform", "System process", "Data loaded", t.key, note)
        engine.reassess(db, t.id, "Initial assessment")
        for f in db.scalars(select(Finding).where(Finding.tenant_id == t.id)):
            if not engine.needs_review(f):
                f.reviewed = True
    db.commit()
    print(f"Seeded DADM {policy}; systems: {', '.join(sorted(by_key) + real)}; GC AI Register rows: {len(register)}")


if __name__ == "__main__":
    pol = sys.argv[sys.argv.index("--policy") + 1] if "--policy" in sys.argv else "2019"
    seed(reset="--reset" in sys.argv, policy=pol)
