# Requirement traceability

Each challenge requirement, where it is built, and how it is tested. Status: **Done** (built and
tested here), **Partial** (built, needs work for TRL 6), **TRL 6** (needs SSC environment or users).

## Functional

| ID | Requirement | Where | Test | Status |
|---|---|---|---|---|
| FR-01 | Continuous alignment with Canadian rules | engine.reassess, monitoring.ingest, impact | test_flows (policy change, breach) | Done |
| FR-02 | Bring in new or changed requirements | intake.receive (parse, diff, draft) | test_intake, eval agreement | Done (mock LLM); real LLM in TRL 5 run |
| FR-03 | Find affected systems, controls, assessments, evidence | impact.analyze_requirements | eval impact recall/precision | Done |
| FR-04 | System metadata incl. funding, client, AIA, playbooks | models.System, registry | test_register_new_system | Done |
| FR-05 | Standards-based API and connectors | main.py (OpenAPI), connector-sdk | run_pilot, eval | Done |
| FR-06 | Collect and combine from many systems | ingest endpoints, Evidence refs | eval weeks 7 to 10 | Done |
| FR-07 | Add, modify, version, replace, retire requirements | intake.approve, Requirement versions | test_policy_change | Done |
| FR-08 | Assign by system or group, risk, use | engine.applies (level, generative), groups | flows | Partial: rules are code; a rule editor is TRL 6 |
| FR-09 | DADM, AIA, PSD, AI Strategy, ethics | importers/dadm_xml.py, importers/aia.py, seed/official | test_intake, test_real_data, eval | Partial: official DADM (2019, 2025) and real AIA exports loaded; PSD, AI Strategy and ethics still sample text; expert gold set to confirm |
| FR-10 | Extend to NIST, ISO, EU AI Act | Framework.kind = extension (NIST pack) | graph shows NIST | Partial: one sample NIST requirement |
| FR-11 | Rules to traceable controls; non-conformities | Control, Finding, trace view | eval trace_complete | Done |
| FR-12 | Reassess when rules change | impact.run_reassessment | test_policy_change | Done |
| FR-13 | Explanation with requirement, evidence, result, confidence | Finding fields, trace | test_review_and_rbac | Done |
| FR-14 | Five states | engine | eval planted gaps | Done |
| FR-15 | Artefacts: mapping, records, evidence, approvals, exceptions, attestations, remediation, audit | Evidence, Decision, PolicyException, Ticket, AuditEntry | flows | Partial: attestations (signed statements) not yet a separate object |
| FR-16 | Show if artefact came from an authorized person | Evidence.provided_role, authorized | add_evidence route | Done |
| FR-17 | Reviewers validate, reject, modify, annotate; audit log | decision route, separation of duties | test_review_and_rbac | Done |
| FR-18 | Risks of data, models, outputs | metric controls, LLM judge | weeks 7 to 10 | Done |
| FR-19 | Data quality baselines and thresholds | System thresholds, test-system metrics, PSI in SDK | system C | Partial: drift (PSI) is computed but not yet a control |
| FR-20 | Configurable measures and thresholds | System.perf_threshold, R-BIAS criteria | flows | Partial: set by data, no editor in UI yet |
| FR-21 | Output monitoring: accuracy, fairness, consistency, safety | test systems A, B, C | eval | Partial: safety classifier for B not yet built |
| FR-22 | Reports, alerts, ticketing | tickets.py, itsm.py, register export | ticket lifecycle tests | Done (local ITSM); real ITSM in TRL 6 |
| FR-23 | Many departments, independent policies | Tenant scoping; RLS SQL | test_tenant_isolation | Partial: frameworks are shared across tenants |

## Non-functional

| ID | Requirement | Where | Status |
|---|---|---|---|
| NFR-01 | Interoperate with minimal customization | REST, connector SDK, ITSM adapters | Done |
| NFR-02 | Open standards, documented interfaces | OpenAPI, JSON, PostgreSQL, OIDC; OSCAL export planned | Partial |
| NFR-03 | Restrict and monitor access | RBAC, OIDC mode, audit of every action | Done (dev); OIDC with SSC IdP in TRL 6 |
| NFR-04 | Residency, retention, deletion without vendor | config settings, self-hosted stack | Partial: retention jobs not yet scheduled |
| NFR-05 | Explainability, traceability, audit, oversight | findings, trace, audit chain, review | Done |
| NFR-06 | On-premises, private, Canadian cloud | Docker, Helm, no cloud-only services | Done (packaging); deployment in TRL 6 |
| NFR-07 | English and French | UI labels, explanations, alerts | Partial: full French UI text and docs needed |
| NFR-08 | Tenant isolation | tenant filters, RLS policy | Partial: RLS needs per-request tenant setting |
| NFR-09 | Central and scalable, incl. generative and agentic AI | one platform, genai flag | Partial: agentic AI controls not yet defined |
| NFR-10 | Timely | event-driven reassessment | Done (seconds in eval) |
| NFR-11 | Less manual work | intake drafting, auto impact, auto tickets | Done |
| NFR-12 | Measurable results | eval/run_eval.py | Done |

## Added by the team

| ID | Requirement | Where | Status |
|---|---|---|---|
| SEC-01 | Replace personal and sensitive data before any LLM call | privacy/guard.py | Done; see docs/privacy-guard.md |
