"""Assessment engine (FR-11 to FR-14, FR-18).

For each (system, control) pair the engine returns one of five states with a confidence score and
an explanation in English and French. Structured checks use rules. Document evidence with text is
judged by the LLM gateway (privacy guard applied), with confidence from agreement across runs.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..llm import LLMGateway, LLMUnavailable
from ..models import Control, Evidence, Finding, FindingHistory, MetricPoint, Requirement, System, Tenant
from ..privacy import PrivacyBlocked, PrivacyGuard
from . import audit, tickets

ENGINE_VERSION = "engine-1.0"
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV"}
BASE_CERTAINTY = {"met": 0.90, "partial": 0.82, "notmet": 0.85, "unable": 0.48}


def gateway_for(tenant_key: str) -> LLMGateway:
    s = get_settings()
    terms = [t.strip() for t in s.privacy_sensitive_terms.split(",") if t.strip()]
    guard = PrivacyGuard(s.privacy_hmac_key, tenant_key, terms, _max_class(s), s.privacy_block_on_residual)
    return LLMGateway(guard, s)


def active_requirement(db: Session, key: str) -> Requirement | None:
    return db.scalar(select(Requirement).where(Requirement.key == key, Requirement.status == "active"))


def applies(req: Requirement, sys: System) -> bool:
    return sys.impact_level >= req.min_level and (not req.genai_only or sys.genai)


def latest_metric(db: Session, sys: System, kind: str) -> MetricPoint | None:
    return db.scalar(select(MetricPoint).where(MetricPoint.system_id == sys.id, MetricPoint.kind == kind)
                     .order_by(MetricPoint.received_at.desc(), MetricPoint.id.desc()).limit(1))


def r(state, conf, en, fr, **kw):
    return {"state": state, "confidence": round(conf, 2), "en": en, "fr": fr, "evidence_keys": [], "metric": {},
            "model": "", "prompt": "", **kw}


def evaluate(db: Session, sys: System, ctl: Control, req: Requirement, gw: LLMGateway | None) -> dict:
    if not applies(req, sys):
        if req.genai_only and not sys.genai:
            return r("na", 0.99, "This requirement applies only to generative AI systems.",
                     "Cette exigence s'applique seulement aux systèmes d'IA générative.")
        return r("na", 0.99, f"Applies at impact level {ROMAN[req.min_level]} and up. This system is level {ROMAN[sys.impact_level]}.",
                 f"S'applique à partir du niveau d'incidence {ROMAN[req.min_level]}. Ce système est au niveau {ROMAN[sys.impact_level]}.")
    if ctl.type == "auto":
        missing = [f for f in ("owner", "intent", "status", "funding", "client", "aia_id") if not getattr(sys, f)]
        if missing:
            return r("partial", 0.95, f"The registry record is missing: {', '.join(missing)}.",
                     f"Il manque au dossier du registre : {', '.join(missing)}.")
        return r("met", 0.99, "The registry record has owner, intent, status, funding, client and AIA.",
                 "Le dossier du registre contient le responsable, l'objectif, le statut, le financement, le client et l'EIA.")
    if ctl.type == "aia":
        if sys.aia_published:
            return r("met", 0.97, f"Final results for {sys.aia_id} are published on the Open Government Portal.",
                     f"Les résultats finaux de {sys.aia_id} sont publiés sur le Portail du gouvernement ouvert.")
        return r("notmet", 0.90, f"No published final results found for {sys.aia_id or 'this system'}.",
                 f"Aucun résultat final publié pour {sys.aia_id or 'ce système'}.")
    if ctl.type == "metric":
        kind = ctl.metric
        if kind == "perf":
            thr, src = sys.perf_threshold, "system owner's declared target (registry)"
        elif req.criteria.get("threshold") is not None:
            thr, src = float(req.criteria["threshold"]), f"{req.key} v{req.version} (policy text)"
        else:
            from . import params
            p = params.get(db, sys.tenant_id, "fairness.min_ratio", sys.key)
            if not p:
                return r("unable", 0.90, "No fairness threshold is set for this department. The DADM sets no number; "
                         "an approver must set one (parameter fairness.min_ratio).",
                         "Aucun seuil d'équité n'est fixé pour ce ministère. La DPDA ne fixe aucun chiffre; "
                         "un approbateur doit en fixer un (paramètre fairness.min_ratio).")
            thr, src = p.value, f"department parameter fairness.min_ratio v{p.id}: {p.source}"
        m = latest_metric(db, sys, kind)
        if not m:
            return r("unable", 0.90, "No metric data has been received yet.", "Aucune donnée de mesure n'a encore été reçue.")
        snap = {"name": m.name, "value": m.value, "threshold": thr, "threshold_source": src, "period": m.period,
                "model_version": m.model_version}
        if m.value >= thr:
            return r("met", 0.94, f"{m.name} for {m.period} is {m.value:.2f}, at or above the threshold of {thr:.2f}.",
                     f"{m.name} pour {m.period} est de {m.value:.2f}, égal ou supérieur au seuil de {thr:.2f}.", metric=snap)
        return r("notmet", 0.94, f"{m.name} for {m.period} is {m.value:.2f}, below the threshold of {thr:.2f}.",
                 f"{m.name} pour {m.period} est de {m.value:.2f}, sous le seuil de {thr:.2f}.", metric=snap)

    # document evidence
    evs = list(db.scalars(select(Evidence).where(Evidence.system_id == sys.id, Evidence.control_key == ctl.key)))
    good = [e for e in evs if e.authorized]
    keys = [e.key for e in good]
    if not evs:
        return r("unable", 0.95, "No evidence has been submitted for this control.", "Aucune preuve n'a été soumise pour ce contrôle.")
    if not good:
        return r("unable", 0.90, "Evidence was submitted by someone not authorized for this system, so it was not used.",
                 "La preuve a été soumise par une personne non autorisée pour ce système; elle n'a pas été utilisée.",
                 evidence_keys=[e.key for e in evs])
    result = r("met", 0.70, f'Evidence "{good[0].title}" was provided; its content was not machine-checked.',
               f'La preuve « {good[0].title} » a été fournie; son contenu n\'a pas été vérifié automatiquement.', evidence_keys=keys)
    texts = [e.excerpt for e in good if e.excerpt]
    if texts and ctl.rubric and gw:
        try:
            ans = gw.judge_evidence(ctl.rubric, "\n---\n".join(texts))
            v = ans.value.get("verdict", "unable")
            v = v if v in BASE_CERTAINTY else "unable"
            reason = ans.value.get("reason", "")
            miss = ans.value.get("missing") or []
            conf = BASE_CERTAINTY[v] * ans.confidence
            en = reason + (f" Missing: {', '.join(miss)}." if miss else "")
            result = r(v, conf, en, "", evidence_keys=keys, model=ans.model, prompt=ans.prompt_version,
                       privacy=ans.privacy_summary)
        except LLMUnavailable as e:
            return r("unable", 0.0, f"The model could not judge the evidence ({e}). A person must review it.",
                     f"Le modèle n'a pas pu évaluer la preuve ({e}). Une personne doit l'examiner.", evidence_keys=keys)
        except PrivacyBlocked as e:
            return r("unable", 0.0, f"Evidence was not sent to the model: {e} A person must review it.",
                     f"La preuve n'a pas été envoyée au modèle : {e} Une personne doit l'examiner.", evidence_keys=keys)
    need = req.criteria.get("languages") or []
    if need and result["state"] in ("met", "partial"):
        have = sorted({lang for e in good for lang in (e.languages or [])})
        miss = [x for x in need if x not in have]
        if miss:
            up = lambda xs: ", ".join(x.upper() for x in xs)  # noqa: E731
            result.update(state="partial", confidence=0.82,
                          en=f"Required languages: {up(need)}. Evidence covers: {up(have) or 'none'}. Missing: {up(miss)}.",
                          fr=f"Langues requises : {up(need)}. La preuve couvre : {up(have) or 'aucune'}. Manquant : {up(miss)}.")
    return result


def reassess(db: Session, tenant_id: int, reason: str, system_keys: list[str] | None = None,
             control_keys: list[str] | None = None) -> list[dict]:
    """Recompute findings and apply the ticket lifecycle. Returns the list of changed results."""
    tenant = db.get(Tenant, tenant_id)
    gw = gateway_for(tenant.key)
    q = select(System).where(System.tenant_id == tenant_id)
    if system_keys:
        q = q.where(System.key.in_(system_keys))
    controls = {c.key: c for c in db.scalars(select(Control))}
    changes = []
    now = datetime.now(timezone.utc)
    for sys in db.scalars(q):
        existing = {f.control_key: f for f in db.scalars(select(Finding).where(Finding.system_id == sys.id))}
        keys = set(control_keys or controls.keys()) | (set(existing) if not control_keys else set())
        for ck in sorted(keys):
            ctl = controls.get(ck)
            if not ctl:
                continue
            req = active_requirement(db, ctl.requirement_key)
            f = existing.get(ck)
            if not req:
                if f and not f.retired:
                    f.retired = True
                    db.add(FindingHistory(finding_id=f.id, state="retired", confidence=None, requirement_id=f.requirement_id, reason=reason))
                    changes.append({"system": sys.key, "control": ck, "from": f.state, "to": "retired"})
                    tickets.close_all(db, f, "was retired by a policy change", "a été retiré par un changement de politique")
                continue
            res = evaluate(db, sys, ctl, req, gw)
            if not f:
                f = Finding(tenant_id=tenant_id, key=audit.next_key(db, "F", 7700), system_id=sys.id, control_key=ck,
                            requirement_id=req.id, state=res["state"], engine_state=res["state"], confidence=res["confidence"],
                            explanation_en=res["en"], explanation_fr=res["fr"], evidence_keys=res["evidence_keys"],
                            metric_snapshot=res["metric"], engine_version=ENGINE_VERSION, model_version=res["model"],
                            prompt_version=res["prompt"], reviewed=False, updated_at=now)
                db.add(f)
                db.flush()
                db.refresh(f)
                db.add(FindingHistory(finding_id=f.id, state=f.state, confidence=f.confidence, requirement_id=req.id, reason=reason))
                changes.append({"system": sys.key, "control": ck, "from": "none", "to": f.state, "finding": f.key})
                continue
            was_retired = f.retired
            changed = (f.engine_state != res["state"] or f.requirement_id != req.id
                       or abs(f.confidence - res["confidence"]) > 1e-6 or was_retired)
            if not changed:
                continue
            before = f.state
            f.state = f.engine_state = res["state"]
            f.confidence, f.explanation_en, f.explanation_fr = res["confidence"], res["en"], res["fr"]
            f.evidence_keys, f.metric_snapshot, f.requirement_id = res["evidence_keys"], res["metric"], req.id
            f.engine_version, f.model_version, f.prompt_version = ENGINE_VERSION, res["model"], res["prompt"]
            f.reviewed, f.retired, f.updated_at = False, False, now
            db.add(FindingHistory(finding_id=f.id, state=f.state, confidence=f.confidence, requirement_id=req.id, reason=reason))
            changes.append({"system": sys.key, "control": ck, "from": before, "to": f.state, "finding": f.key})
            tickets.on_finding_change(db, f, before)
        sys.needs_reassessment = False
    db.flush()
    return changes


def needs_review(f: Finding) -> bool:
    s = get_settings()
    return (not f.retired and not f.reviewed
            and (f.confidence < s.review_confidence_threshold or f.state in ("partial", "notmet", "unable")))


def _max_class(s) -> str:
    if s.llm_mode == "mock":
        return s.llm_max_classification
    from ..llm import models
    try:
        return models.max_classification(s)
    except ValueError:
        return s.llm_max_classification
