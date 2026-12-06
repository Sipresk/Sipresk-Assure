# TRL 6 readiness: what is left and who must provide it

TRL 6 means a full prototype working in SSC's environment with real systems and real users.
Code alone cannot reach it. This list separates what the team builds from what SSC provides.

## Team builds

| Item | Why | Size |
|---|---|---|
| Per-request tenant setting for PostgreSQL row-level security (`SET app.tenant_id`) and connect as `aigov_app` | Makes isolation hold even if a query forgets a filter (NFR-08) | Small |
| Database migrations (Alembic) | Safe upgrades in a real environment | Small |
| Rule editor in the UI for applicability and thresholds | FR-08, FR-20 without code changes | Medium |
| Attestation object (signed statement by an approver) | FR-15 | Small |
| Retention and deletion jobs driven by settings | NFR-04 | Small |
| Local named-entity model in the privacy guard | Catch names without titles | Medium |
| Safety classifier and consistency checks for generative systems | FR-21 | Medium |
| Agentic AI controls (tool use, autonomy limits, logs) | NFR-09 | Medium |
| OSCAL export of controls and assessment results | NFR-02 | Medium |
| Full French interface text and French documentation | NFR-07 | Medium |
| Platform monitoring, backups, incident runbook | Operations | Medium |
| Load test with 500 systems and 20 tenants | Scale evidence | Small |

## SSC provides

| Item | Why |
|---|---|
| A test environment (on premises, private cloud or Canadian cloud) and its security level | Run where it will live |
| Identity provider details (OIDC issuer, audience, role and tenant claims) | Real sign-in (`AIGOV_AUTH_MODE=oidc`) |
| Test instance of the ITSM tool (BMC or ServiceNow) and a Teams webhook | Real tickets and alerts |
| At least one real AI system, its AIA, and its owner | Real governed system |
| People in the roles: framework admin, compliance reviewer, approver, auditor | Real use and feedback |
| Security assessment and authorization (SA&A) process and a privacy impact assessment (PIA) | Permission to operate |
| GPU capacity for the LLM, or approval of a Canadian-hosted endpoint | Keep data in Canada |

## Exit criteria for TRL 6

1. Deployed with the Helm chart in SSC's environment, signed in through SSC's identity provider.
2. At least one real SSC AI system and two tenants running for 8 or more weeks.
3. A real or rehearsed policy change processed end to end, with measured recall at target.
4. Tickets created in SSC's ITSM test instance and closed by the platform.
5. SSC reviewers' feedback recorded, with changes made and re-tested.
6. SA&A started with no blocking findings; PIA completed.
