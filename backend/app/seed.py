"""Load the catalogue, the official sources and the demo data.

  python -m app.seed [--reset] [--policy 2019|2025]

By default the official DADM 2019 text is loaded, so the June 2025 amendment can be replayed as a
real policy change (Frameworks and intake page, or the evaluation harness). Use --policy 2025 to
start from the text in force today.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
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
    OperatingParameter,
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


STATUS = {"in production": "Production", "in development": "Design", "retired": "Retired"}
PORTAL = "https://open.canada.ca/data/en/dataset/"


def _tokens(text: str) -> set[str]:
    text = re.sub(r"(?i)algorithmic impact assessments?( results)?|\baia\b|\(.*?\)", " ", text.lower())
    return {w for w in re.findall(r"[a-z]{3,}", text)} - {"the", "and", "for", "with", "using", "system", "tool", "model"}


DEPT_IN_REGISTER = {"cic": "IRCC", "esdc-edsc": "ESDC", "cbsa-asfc": "CBSA", "vac-acc": "VAC", "rcmp-grc": "RCMP", "tc": "TC",
                    "tbs-sct": "TBS", "pwgsc-tpsgc": "PSPC", "phac-aspc": "PHAC", "ic": "ISED", "cfia-acia": "CFIA"}


def match_register(title: str, dept: str, register: dict[str, RegisterEntry]) -> RegisterEntry | None:
    """Link an AIA to its GC AI Register row by name: strong name match, or a fair one in the same department."""
    t = _tokens(title)
    best, score = None, 0.0
    for e in register.values():
        u = _tokens(e.name_en)
        sc = len(t & u) / max(1, len(t | u))
        if sc > score:
            best, score = e, sc
    same = best is not None and f"-{DEPT_IN_REGISTER.get(dept, '?')}-" in f"-{best.register_id}-"
    return best if best and (score >= 0.6 or (score >= 0.3 and same)) else None


def _short(title: str) -> str:
    t = re.sub(r"(?i)^(algorithm(ic)? impact assessments?( results)?|assessments)\s*[-–:]?\s*", "", title.strip())
    return t[:1].upper() + t[1:] if t else title


def _add_evidence(db, tenant: Tenant, sysobj: System, items: list[dict], salt: str) -> None:
    for e in items:
        db.add(Evidence(tenant_id=tenant.id, key=audit.next_key(db, "EV", 880), system_id=sysobj.id,
                        control_key=e["ctl"], title=e["title"][:300], ref=e["ref"],
                        sha256=hashlib.sha256((salt + e["ref"] + e["excerpt"]).encode()).hexdigest(),
                        languages=e["languages"], excerpt=e["excerpt"], provided_by=e["provided_by"],
                        provided_role="Published source"))


def _answer_items(answers: dict, version: str, ref_prefix: str, who: str) -> list[dict]:
    return [{"ctl": e["control"], "title": f"AIA answer {e['answer']}: {e['question'][:200]}", "ref": f"{ref_prefix}#{e['field']}",
             "languages": ["en", "fr"], "excerpt": e["text"], "provided_by": who}
            for e in aia.answers_to_evidence(answers, version)]


def load_real_systems(db, tenant: Tenant, register: dict[str, RegisterEntry]) -> list[str]:
    """Every published AIA we hold: two full exports (systems.yaml) and the corpus of published AIAs."""
    spec = load_yaml("official/systems.yaml")
    full = {s["dataset_id"]: s for s in spec["systems"]}
    cat = {r["aia_id"]: r for r in csv.DictReader(open(SEED / "official/aia-corpus/aia_catalogue.csv", encoding="utf-8"))}
    answers = {}
    for line in (SEED / "official/aia-corpus/aia_answers.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            a = json.loads(line)
            answers[a["aia_id"]] = a["answers"]
    keys, counters = [], {}
    for did, c in sorted(cat.items(), key=lambda kv: (kv[1]["department_code"], kv[1]["date"])):
        dept, version = c["department_code"], c["tool_version"]
        s = full.get(did)
        if s:
            d = aia.load(SEED / "official" / s["aia_file"])
            data, src, salt = d["data"], f"aia://{s['aia_file'].split('/')[-1]}", d["_sha256"]
            info = aia.summary(d)
            key, name, intent = s["key"], s["name"], info["decision"][:600] or c["title"]
        else:
            data, src, salt, info = answers.get(did), f"aia-corpus://{did}", did, {}
            counters[dept] = counters.get(dept, 0) + 1
            key = f"SYS-{DEPT_IN_REGISTER.get(dept, dept.split('-')[0].upper())}-{counters[dept]:02d}"
            name = _short(c["title"])
            intent = name
        published = {"raw": int(c["published_raw"]), "mitigation": int(c["published_mitigation"] or 0),
                     "level": int(c["published_level"])} if c["published_level"] else {}
        computed = aia.score(data, version) if data else {}
        level = published.get("level") or computed.get("level") or 1
        reg = match_register(c["title"], dept, register)
        status = STATUS.get((reg.status_en if reg else "").lower(), "Unknown")
        sysobj = System(tenant_id=tenant.id, key=key, name=name, owner=c["department"] + (f", {info['branch']}" if info.get("branch") else ""),
                        intent=intent, status=s["status"] if s else status, funding="", client=s["client"] if s else "",
                        objectives=info.get("program", ""), vendor=s["vendor"] if s else "", group=s["group"] if s else "",
                        genai=False, aia_id=info.get("project_id") or did, impact_level=level, aia_published=True,
                        perf_metric="", perf_threshold=0.0, fair_metric="",
                        register=dict(reg.row) if reg else {},
                        aia={"dataset": PORTAL + did, "date": c["date"], "tool_version": version, "published": published,
                             "computed": computed, "answers": "full export" if s else ("multiple-choice answers" if data else "PDF only"),
                             "level_source": "published results" if published else "recomputed"})
        db.add(sysobj)
        db.flush()
        if reg:
            reg.linked_system = key
        who = f"AIA results ({version}), {c['department']}"
        items = _answer_items(data, version, src, who) if data else []
        if s:
            items += [{**e, "provided_by": f"Published record, {c['department']}"} for e in s.get("evidence", [])]
        _add_evidence(db, tenant, sysobj, items, salt)
        note = f"{did}; tool {version}; level {level} ({sysobj.aia['level_source']})"
        if published and computed and (published["level"], published["raw"]) != (computed["level"], computed["raw"]):
            note += f"; recomputed raw {computed['raw']} level {computed['level']} differs from published raw {published['raw']} level {published['level']}"
        audit.append(db, tenant.id, "Platform", "System process", "System loaded from published AIA", key, note)
        keys.append(key)
    db.flush()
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
    for prm in demo.get("parameters", []):
        t = tenants[prm["tenant"]]
        db.add(OperatingParameter(tenant_id=t.id, key=prm["key"], system_key=prm.get("system", ""), value=float(prm["value"]),
                                  source=" ".join(prm["source"].split()), set_by="Seed (SSC decision record)"))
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
