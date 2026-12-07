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

from ..models import Control, Framework, Requirement, SourceVersion, System, Tenant
from ..llm import LLMUnavailable
from ..privacy import PrivacyBlocked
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


def diff_by_key(old: dict[str, str], old_keys: dict[str, str], new: dict[str, str], new_keys: dict[str, str],
                fw_code: str) -> list[dict]:
    """Compare two versions clause by clause using stable requirement keys instead of clause numbers.

    A clause can change number between versions (peer review is 6.3.4 in 2019 and 6.3.7 in 2025). With
    a key map, the same obligation is compared with itself, whatever its number.
    """
    def by_key(clauses, keys):
        return {keys.get(c) or f"R-{fw_code}-{c}": (c, t) for c, t in clauses.items()}
    o, n = by_key(old, old_keys), by_key(new, new_keys)
    out = []
    for key, (clause, text) in n.items():
        if key not in o:
            out.append({"key": key, "clause": clause, "change": "added", "new": text})
            continue
        oc, ot = o[key]
        if ot == text:
            if oc != clause:
                out.append({"key": key, "clause": clause, "change": "moved", "from": oc, "new": text})
            continue
        ch = {"key": key, "clause": clause, "change": "modified", "old": ot, "new": text,
              "similarity": round(difflib.SequenceMatcher(None, ot, text).ratio(), 3)}
        if oc != clause:
            ch["from"] = oc
        out.append(ch)
    for key, (clause, text) in o.items():
        if key not in n:
            out.append({"key": key, "clause": clause, "change": "retired", "old": text})
    return out


def _appendix_level(text: str) -> int | None:
    m = re.search(r"(?:impact level|niveau d'incidence) (IV|III|II|I)\b", text)
    if m:
        return {"I": 1, "II": 2, "III": 3, "IV": 4}[m.group(1)]
    return 1 if re.search(r"(all impact levels|tous les niveaux d'incidence)", text) else None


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
            clause_keys: dict[str, str] | None = None, auto_approve: bool = False,
            titles: dict[str, list[str]] | None = None, defaults: dict[str, dict] | None = None,
            text_fr: str | None = None) -> dict:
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
    if clause_keys:
        old_keys = {r.clause_ref: r.key for r in db.scalars(select(Requirement).where(
            Requirement.framework_id == fw.id, Requirement.status == "active"))}
        changes = diff_by_key(old, old_keys, new, clause_keys, fw.code)
    else:
        changes = diff_clauses(old, new)
    gw = gateway_for(user.tenant_key)
    clause_keys, titles, defaults = clause_keys or {}, titles or {}, defaults or {}
    fr = parse_clauses(text_fr) if text_fr else {}
    if fr and set(fr) != set(new):
        raise ValueError(f"The French text has different clauses: only in English {sorted(set(new) - set(fr))}, "
                         f"only in French {sorted(set(fr) - set(new))}.")
    drafts = []
    for ch in changes:
        key = ch.get("key") or clause_keys.get(ch["clause"]) or _key_for_clause(db, fw, ch["clause"]) or f"R-{fw.code}-{ch['clause']}"
        if ch["change"] == "moved" and not ch.get("key"):
            continue
        cur = active_requirement(db, key)
        ver = (cur.version + 1) if cur else _next_version(db, key)
        t_en, t_fr = (titles.get(key) or [None, None])[:2]
        if ch["change"] == "moved":
            d = Requirement(framework_id=fw.id, key=key, version=ver, status="draft", clause_ref=ch["clause"],
                            title_en=cur.title_en, title_fr=cur.title_fr, min_level=cur.min_level, genai_only=cur.genai_only,
                            criteria=dict(cur.criteria or {}), source_version_id=sv.id, change_kind="moved", draft_confidence=1.0,
                            draft_rationale=f"Same text, new number (was {ch['from']}).")
        elif ch["change"] == "retired":
            d = Requirement(framework_id=fw.id, key=key, version=ver, status="draft", clause_ref=ch["clause"],
                            title_en=cur.title_en if cur else _title(ch["old"]), min_level=cur.min_level if cur else 1,
                            criteria={}, source_version_id=sv.id, change_kind="retired", draft_confidence=1.0,
                            draft_rationale="Clause no longer present in the new version.")
        else:
            try:
                ans = gw.extract_requirement(ch["new"])
                lvl, genai, crit = _fields_from_extraction(ans.value)
                conf = ans.confidence
                why = (f"{ans.value.get('obligation', '')} [model {ans.model}, prompt {ans.prompt_version}, "
                       f"privacy: {ans.privacy_summary}]")
            except PrivacyBlocked as e:
                lvl, genai, crit, conf = (cur.min_level if cur else 1), False, {}, 0.0
                why = f"Not sent to the model: {e} A framework admin must set the fields."
            except LLMUnavailable as e:
                lvl, genai, crit, conf = (cur.min_level if cur else 1), False, {}, 0.0
                why = f"The model gave no usable answer ({e}). A framework admin must set the fields."
            extra = defaults.get(key) or {}
            for k, v in extra.items():
                if k != "note" and k not in crit:
                    crit[k] = v
            if extra.get("note"):
                why += f" Departmental parameter: {extra['note']}"
            fr_text = fr.get(ch["clause"], "")
            lv_en, lv_fr = _appendix_level(ch["new"]), _appendix_level(fr_text)
            if fr_text and lv_en != lv_fr:
                conf = min(conf, 0.5)
                why += f" WARNING: the English and French texts give different Appendix C levels ({lv_en} and {lv_fr})."
            d = Requirement(framework_id=fw.id, key=key, version=ver, status="draft", clause_ref=ch["clause"],
                            title_en=t_en or _title(ch["new"]), title_fr=t_fr or (cur.title_fr if cur else ""),
                            text=ch["new"], text_fr=fr_text, min_level=lvl, genai_only=genai,
                            criteria=crit, source_version_id=sv.id, change_kind=ch["change"],
                            draft_confidence=conf, draft_rationale=why)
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
            "title": d.title_en, "text": d.text, "text_fr": d.text_fr, "min_level": d.min_level, "genai_only": d.genai_only, "criteria": d.criteria,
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
        if d.change_kind != "moved":  # same text under a new number changes nothing for systems
            changed_keys.append(d.key)
    for old in db.scalars(select(SourceVersion).where(SourceVersion.framework_id == sv.framework_id, SourceVersion.status == "approved")):
        old.status = "superseded"
    sv.status = "approved"
    audit.append(db, user.tenant_id, user.display_name, user.role_name, "Policy version approved",
                 f"source {sv.id} v{sv.version}", f"{len(changed_keys)} requirements: {', '.join(changed_keys)}")
    out = {"approved": changed_keys}
    if run_impact and changed_keys:
        # Policies are shared by all departments; each tenant gets its own impact run over its own systems.
        trigger = f"Policy version {sv.version} approved"
        out["impact_runs"] = {}
        for t in db.scalars(select(Tenant).order_by(Tenant.id)):
            if t.id == user.tenant_id:
                ctx = user
            else:
                if not db.scalar(select(System.id).where(System.tenant_id == t.id).limit(1)):
                    continue
                ctx = CurrentUser(0, "platform", "Platform", "platform_admin", t.id, t.key)
            run = impact.analyze_requirements(db, ctx, changed_keys, before, trigger=trigger)
            out["impact_runs"][t.key] = run.id
            if t.id == user.tenant_id:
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
