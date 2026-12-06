# Architecture

## Layers

```
Policy sources        Governed AI systems          Enterprise systems
(DADM, AIA, ...)      (connector SDK)              (identity, records, ITSM, ML)
        \                    |                            /
         +------------  Integration layer (REST API, OpenAPI)  ------------+
                                     |
   +------------------------- Platform core ------------------------------+
   | Regulation intake | System registry | Risk monitoring                |
   |                 Governance graph (PostgreSQL tables)                 |
   | Assessment engine | Change impact   | Human review                   |
   | Trust layer: RBAC, tenants, hash-chained audit, privacy guard, EN/FR |
   +----------------------------------------------------------------------+
                                     |
        Reports and dashboards   Alerts and tickets   Public register export
```

## Components and code

| Component | Code | Notes |
|---|---|---|
| Integration layer | `backend/app/main.py` | REST, OpenAPI at `/docs`; connector endpoints use a per-system key |
| Regulation intake | `services/intake.py` | Clause parser, version diff (including moved clauses), LLM drafting, admin approval |
| System registry | `services/registry.py` | AIA import, groups, applicability, connector keys (hashed) |
| Governance graph | `models.py`, `services/views.py` | Requirement versions are rows; links are foreign keys; old versions kept |
| Assessment engine | `services/engine.py` | Five states, explanations in EN and FR, confidence, review routing |
| Change impact | `services/impact.py` | Walks requirement to control to system to evidence; old and new applicability |
| Risk monitoring | `services/monitoring.py` | Thresholds, breach events, event-driven reassessment |
| Human review | `main.py` decision and exception routes | Separation of duties; decisions never overwrite history |
| Tickets and alerts | `services/tickets.py`, `services/itsm.py` | Lifecycle with auto-close, re-open, hold; ServiceNow and BMC adapters |
| Audit log | `services/audit.py` | Append-only, SHA-256 chain per tenant, verify endpoint |
| Privacy guard | `privacy/guard.py` | Detect, classify, replace with keyed HMAC tokens, re-check, restore |
| LLM gateway | `llm/gateway.py` | OpenAI-compatible; self-consistency confidence; offline mock |
| Security | `security.py` | Dev header or OIDC JWT; role permissions; tenant scoping |

## Data model (graph view)

Nodes: Framework, SourceVersion, Requirement (one row per version), Control, System, Evidence,
MetricPoint, Finding, FindingHistory, Decision, PolicyException, Ticket, Alert, ImpactRun, AuditEntry.

Edges: Framework to Requirement, Requirement to Control (by requirement key, so a control survives
a new version), Control to Finding to System, Finding to Evidence (by key), Finding to Requirement
version used, Decision and Ticket to Finding.

A single PostgreSQL database holds everything (see `docs/adr/0002-graph-in-postgres.md`). Traversals
are joins; the graph has hundreds to low thousands of nodes per department, which PostgreSQL handles easily.

## How a finding is made

1. Find the active version of the control's requirement.
2. If the system's AIA level or AI type means it does not apply: **not applicable**.
3. Registry and AIA controls: rule checks.
4. Metric controls: latest value against the threshold (system threshold for quality, policy threshold for fairness).
5. Document controls: no evidence gives **unable to determine**; evidence with text is judged by the
   LLM against the control's rubric, after the privacy guard; language rules (for example EN and FR) are
   checked from evidence metadata.
6. Confidence = base certainty of the verdict x agreement across several LLM runs. Below 0.60, or any
   result that is not met, goes to the review queue.
7. Engine, model and prompt versions are stored so the result can be reproduced.
