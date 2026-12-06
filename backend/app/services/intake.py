"""Regulation intake (FR-02, FR-07, FR-10, FR-11).

receive(): store a new policy version, split it into clauses, compare it clause by clause with the
last approved version, and ask the LLM gateway to draft a structured requirement for every clause
that was added or changed. Drafts wait for a framework admin.

approve(): turn approved drafts into active requirement versions, retire the old versions, create
controls for new requirements, then run change impact analysis.
"""
from __future__ import annotations

import difflib
import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Control, Framework, Requirement, SourceVersion
from ..security import CurrentUser
from . import audit, impact
from .engine import active_requirement, gateway_for

CLAUSE_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(.+)$")


def parse_clauses(text: str) -> dict[str, str]:
    """Split policy text into numbered clauses. Lines that do not start a clause join the current one."""
    clauses: dict[str, str] = {}
    cur = None
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = CLAUSE_RE.match(line)
        if m:
            cur = m.group(1)
            clauses[cur] = m.group(2).strip()
        elif cur and line.strip():
            clauses[cur] += " " + line.strip()
    return clauses


def diff_clauses(old: dict[str, str], new: dict[str, str]) -> list[dict]:
    """Return added, modified, retired and moved clauses. Moved = same text under a new number."""
    out = []
    gone = {k: v for k, v in old.items() if k not in new}
    for k, v in new.items():
        if k in old:
            ratio = difflib.SequenceMatcher(None, old[k], v).ratio()
            if old[k] != v:
                out.append({"clause": k, "change": "modified", "similarity": round(ratio, 3), "old": old[k], "new": v})
            continue
        match = max(gone.items(), key=lambda kv: difflib.SequenceMatcher(None, kv[1], v).ratio(), default=None)
        if match and difflib.SequenceMatcher(None, match[1], v).ratio() > 0.9:
            out.append({"clause": k, "change": "moved", "from": match[0], "new": v})
            gone.pop(match[0])
        else:
            out.append({"clause": k, "change": "added", "new": v})
    for k, v in gone.items():
        out.append({"clause": k, "change": "retired", "old": v})
    return out


def _title(text: str) -> str:
    head, _, rest = text.partition(".")
    return (rest.strip().split(". ")[0] if rest else head).rstrip(".")[:280]


def _fields_from_extraction(v: dict) -> tuple[int, bool, dict]:
    lvl = int(v.get("min_level") or 1)
    crit = {}
    if v.get("languages"):
        crit["languages"] = list(v["languages"])
    if v.get("threshold") is not None:
        crit["threshold"] = float(v["threshold"])
    return max(1, min(4, lvl)), bool(v.get("genai_only")), crit


def receive(db: Session, user: CurrentUser, framework_code: str, version: str, text: str,
            clause_keys: dict[str, str] | None = None, auto_approve: bool = False) -> dict:
    fw = db.scalar(select(Framework).where(Framework.code == framework_code))
    if not fw:
        raise ValueError(f"Unknown framework {framework_code}")
    sha = hashlib.sha256(text.encode()).hexdigest()
    prev = db.scalar(select(SourceVersion).where(SourceVersion.framework_id == fw.id, SourceVersion.status == "approved")
                     .order_by(SourceVersion.id.desc()).limit(1))
    if prev and prev.sha256 == sha:
        return {"source_version_id": prev.id, "changes": [], "drafts": [], "note": "No change: same text as the approved version."}
    sv = SourceVersion(framework_id=fw.id, version=version, text=text, sha256=sha)
    db.add(sv)
    db.flush()
    old = parse_clauses(prev.text) if prev else {}
    new = parse_clauses(text)
    changes = diff_clauses(old, new)
    gw = gateway_for(user.tenant_key)
    clause_keys = clause_keys or {}
    drafts = []
    for ch in changes:
        if ch["change"] == "moved":
            continue
        key = clause_keys.get(ch["clause"]) or _key_for_clause(db, fw, ch["clause"]) or f"R-{fw.code}-{ch['clause']}"
        cur = active_requirement(db, key)
        ver = (cur.version + 1) if cur else _next_version(db, key)
        if ch["change"] == "retired":
            d = Requirement(framework_id=fw.id, key=key, version=ver, status="draft", clause_ref=ch["clause"],
                            title_en=cur.title_en if cur else _title(ch["old"]), min_level=cur.min_level if cur else 1,
                            criteria={}, source_version_id=sv.id, change_kind="retired", draft_confidence=1.0,
                            draft_rationale="Clause no longer present in the new version.")
        else:
            ans = gw.extract_requirement(ch["new"])
            lvl, genai, crit = _fields_from_extraction(ans.value)
            d = Requirement(framework_id=fw.id, key=key, version=ver, status="draft", clause_ref=ch["clause"],
                            title_en=_title(ch["new"]), title_fr=cur.title_fr if cur else "", min_level=lvl, genai_only=genai,
                            criteria=crit, source_version_id=sv.id, change_kind=ch["change"],
                            draft_confidence=ans.confidence,
                            draft_rationale=f"{ans.value.get('obligation', '')} [model {ans.model}, prompt {ans.prompt_version}, "
                                            f"privacy: {ans.privacy_summary}]")
        db.add(d)
        db.flush()
        drafts.append(_draft_dict(d))
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Policy version received",
                 f"{fw.code} {version}", f"{len(changes)} clause changes; {len(drafts)} drafts")
    result = {"source_version_id": sv.id, "framework": fw.code, "version": version,
              "changes": changes, "drafts": drafts}
    if auto_approve:
        result["approval"] = approve(db, user, sv.id, run_impact=bool(prev))
    return result


def _key_for_clause(db: Session, fw: Framework, clause: str) -> str | None:
    r = db.scalar(select(Requirement).where(Requirement.framework_id == fw.id, Requirement.clause_ref == clause)
                  .order_by(Requirement.id.desc()).limit(1))
    return r.key if r else None


def _next_version(db: Session, key: str) -> int:
    r = db.scalar(select(Requirement).where(Requirement.key == key).order_by(Requirement.version.desc()).limit(1))
    return (r.version + 1) if r else 1


def _draft_dict(d: Requirement) -> dict:
    return {"id": d.id, "key": d.key, "version": d.version, "change": d.change_kind, "clause": d.clause_ref,
            "title": d.title_en, "min_level": d.min_level, "genai_only": d.genai_only, "criteria": d.criteria,
            "confidence": d.draft_confidence, "rationale": d.draft_rationale}


def drafts_for(db: Session, source_version_id: int) -> list[dict]:
    return [_draft_dict(d) for d in db.scalars(select(Requirement).where(Requirement.source_version_id == source_version_id,
                                                                     Requirement.status == "draft"))]


def approve(db: Session, user: CurrentUser, source_version_id: int, edits: dict[int, dict] | None = None,
            reject: list[int] | None = None, run_impact: bool = True) -> dict:
    sv = db.get(SourceVersion, source_version_id)
    now = datetime.now(timezone.utc)
    changed_keys, before = [], {}
    for d in db.scalars(select(Requirement).where(Requirement.source_version_id == sv.id, Requirement.status == "draft")):
        if reject and d.id in reject:
            d.status = "rejected"
            continue
        for k, v in (edits or {}).get(d.id, {}).items():
            setattr(d, k, v)
        cur = active_requirement(db, d.key)
        if cur:
            before[d.key] = cur.id
            cur.status, cur.valid_to = "retired", now
        if d.change_kind == "retired":
            d.status, d.valid_to = "retired", now
        else:
            d.status, d.valid_from = "active", now
            _ensure_control(db, d)
        d.approved_by = user.display_name
        changed_keys.append(d.key)
    for old in db.scalars(select(SourceVersion).where(SourceVersion.framework_id == sv.framework_id, SourceVersion.status == "approved")):
        old.status = "superseded"
    sv.status = "approved"
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Policy version approved",
                 f"source {sv.id} v{sv.version}", f"{len(changed_keys)} requirements: {', '.join(changed_keys)}")
    out = {"approved": changed_keys}
    if run_impact and changed_keys:
        run = impact.analyze_requirements(db, user, changed_keys, before, trigger=f"Policy version {sv.version} approved")
        out["impact_run_id"] = run.id
        out["impact"] = run.report
    return out


def _ensure_control(db: Session, req: Requirement) -> None:
    if db.scalar(select(Control).where(Control.requirement_key == req.key)):
        return
    ctype = "metric" if "threshold" in req.criteria else "doc"
    db.add(Control(key="CTL-" + req.key.removeprefix("R-"), requirement_key=req.key, title_en=req.title_en,
                   title_fr=req.title_fr, type=ctype, metric="fair" if ctype == "metric" else "",
                   rubric="" if ctype == "metric" else "The evidence must mention " + ", ".join(
                       w for w in re.findall(r"[a-z]{6,}", req.title_en.lower())[:3]) + "."))
    db.flush()
