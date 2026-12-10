# Sipresk Assure: Continuous AI Governance and Assurance Platform

Sipresk Assure keeps a register of AI systems and checks each one against Government of Canada rules
(Directive on Automated Decision-Making, Algorithmic Impact Assessment, Policy on Service and Digital,
AI Strategy, AI ethics). When a rule, a piece of evidence or a metric changes, Sipresk Assure finds the
affected systems and reassesses them. Every result is explained, traceable, auditable and reviewed by a person.

Live demo: **https://assure.sipresk.ca**. Built by Sipresk for the Shared Services Canada (SSC) AI governance challenge.

![Sipresk Assure framework](docs/screenshots/00-framework.png)

## How it works, simply:

1. **Read the rule.** The official TBS text (English and French) is loaded and compared, clause by clause, with the version in force.
2. **Draft and approve.** A language model drafts each changed requirement with a confidence score. A person approves it.
3. **Find what is affected.** The governance graph links framework, requirement, control, AI system, evidence and finding, so Sipresk Assure knows exactly which systems and controls a change touches.
4. **Reassess.** Only the affected pairs are rechecked. Each finding gives the requirement, the evidence, the result (met, partially met, not met, not applicable, unable to determine) and a confidence score.
5. **Review and act.** Reviewers validate or change findings. Gaps open tickets with due dates and alerts; overdue tickets escalate; tickets close by themselves when the control passes.

## Results on real data

| What we measured | Result |
|---|---|
| Real DADM change (2019 to June 2025): changes found | 31 (20 modified, 7 added, 4 retired) |
| Affected system-control pairs found | 1,228 across 42 systems; recall 1.00, precision 1.00 |
| Policy change to full reassessment | 2 seconds |
| Metric breach to ticket and alert | 0.6 seconds |
| AIA impact level recomputed from official AIA exports | matches the published level for 30 of 32 |
| Findings traceable to clause, evidence and result | 100% |
| Automated tests | 38 pass |

Data used: the official DADM XML from TBS (2019 and 2025, English and French), all 39 published AIAs
(11 departments), the full GC AI Register (412 systems), and three running test AI systems that send live
metrics. See `docs/real-data.md` and `backend/seed/official/SOURCES.md`.

## See it in action

The screenshots below come from this repository running locally after `python -m app.seed --reset`,
the test-system pilot (weeks 7 to 10) and a replay of the June 2025 DADM amendment.

### 1. Dashboard
Registered systems, compliance score, open tickets and the latest alerts, including escalations.
![Dashboard](docs/screenshots/01-dashboard.png)

### 2. Frameworks and intake
Load the official 2025 DADM text; Sipresk Assure compares it with the version in force and drafts each requirement.
![Intake](docs/screenshots/02-intake.png)

### 3. Change impact
After approval: 31 changed requirements, 32 affected controls, every affected system, and the before and after result for each pair.
![Change impact](docs/screenshots/03-impact.png)

### 4. Governance graph
Frameworks, requirement versions, controls and systems, linked. This is how Sipresk Assure knows what a change touches.
![Governance graph](docs/screenshots/04-graph.png)

### 5. Findings
Each finding: requirement, result, confidence and a plain-language explanation.
![Findings](docs/screenshots/05-findings.png)

### 6. Review queue (shown in French)
Reviewers validate, reject, modify or annotate. The whole interface works in English and French.
![Review queue in French](docs/screenshots/06-review.png)

### 7. Risk monitoring
Live metrics from a test system against its thresholds, with department-owned operating parameters.
![Monitoring](docs/screenshots/07-monitoring.png)

### 8. Alerts and tickets
Tickets open, escalate when overdue, re-open if a fix does not hold, and close by themselves when the control passes.
![Tickets](docs/screenshots/08-tickets.png)

### 9. Audit log
Every action, hash-chained. "Verify chain" checks that nothing was changed afterwards.
![Audit log](docs/screenshots/09-audit.png)

### 10. Trace explorer
From the policy clause to the requirement, control, evidence, finding and history, on one page.
![Trace](docs/screenshots/10-trace.png)

### 11. GC AI Register (real data)
All 412 registered GC AI systems, searchable, with links to the systems Sipresk Assure governs.
![GC AI Register](docs/screenshots/11-gc-register.png)

### 12. Real systems from published AIAs
The 39 published AIAs loaded as systems in a separate department tenant, each with its recomputed impact level.
![Systems from real AIAs](docs/screenshots/12-systems-real.png)

### 13. AI model choice
The platform admin picks the model: local open-weight models served in Canada, or a hosted API (OpenAI, Claude).
![AI model](docs/screenshots/13-ai-model.png)

### 14. Privacy guard
What the model actually receives: personal data replaced by keyed tokens before any model call.
![Privacy guard](docs/screenshots/14-privacy.png)

### 15. Public register export
Records exported in the GC AI Register column format.
![Register export](docs/screenshots/15-register-export.png)

## What is in the repo

| Folder | What it is |
|---|---|
| `backend/` | FastAPI service: data model, governance graph, assessment engine, change impact, monitoring, review, tickets, hash-chained audit log, privacy guard, LLM gateway |
| `backend/seed/official/` | Official sources: DADM XML (2019, 2025), GC AI Register CSV, AIA exports, CBSA peer review |
| `backend/eval/` | TRL 5 evaluation harness with a reference answer set (`gold.yaml`); writes `report.md` |
| `connector-sdk/` | Small Python package a governed AI system uses to send metrics and events |
| `test-systems/` | Three real test AI systems with planted faults: ticket classifier (A), knowledge assistant with retrieval (B), eligibility pre-screen (C) |
| `web/` | React web app: dashboard, registry, intake, graph, findings, review, monitoring, impact, tickets, audit, trace, register export, privacy preview; English and French |
| `deploy/` | Helm chart, PostgreSQL hardening (append-only audit, row-level security) |
| `docs/` | Architecture, requirement traceability, privacy guard, TRL 5 plan, TRL 6 readiness, decisions |

## Quick start

### With Docker Compose

```bash
cp .env.example .env        # set a long random AIGOV_PRIVACY_HMAC_KEY
docker compose up --build
# web:  http://localhost:8080   API docs: http://localhost:8000/docs
```

### Without Docker

```bash
# backend (SQLite for a quick local run; PostgreSQL for anything else)
cd backend && pip install -e ".[dev]" && pip install -e ../connector-sdk scikit-learn numpy
python -m app.seed --reset
uvicorn app.main:app --port 8000

# web (new terminal)
cd web && npm install && npm run dev      # http://localhost:5173

# push weeks 7 to 10 from the three test systems (new terminal)
cd test-systems && python run_pilot.py --weeks 7 8 9 10
```

In development, pick a demo user at the top of the web app: `owner`, `reviewer`, `admin`,
`approver`, `auditor` or `platform`. The `goc-reviewer`, `goc-auditor` and `goc-admin` users are
in a second tenant that holds the 39 real systems (this also shows tenant isolation).

`python -m app.seed --reset` starts from the official 2019 DADM text so the 2025 amendment can be
replayed. Add `--policy 2025` to start from the text in force today.

### Run the checks

```bash
cd backend
pytest -q                    # 38 tests: privacy, intake, real data, LLM remote path, flows, RBAC, tenants, audit, tickets, escalation, hosted models
python -m eval.run_eval      # TRL 5 measures against eval/gold.yaml -> eval/report.md
```

### Use a real LLM

The model is a choice, not fixed. Presets are in `backend/llm-models.yaml` (default `8b`):

| Key | Model | GPUs |
|---|---|---|
| `8b` (default) | Llama 3.1 8B Instruct | 1 |
| `qwen7b` | Qwen2.5 7B Instruct | 1 |
| `qwen14b` | Qwen2.5 14B Instruct | 1 (40 GB+) |
| `qwen32b` | Qwen2.5 32B Instruct | 2 |
| `llama70b` | Llama 3.1 70B Instruct, AWQ 4-bit | 2 (80 GB) |
| `openai` | OpenAI API (hosted; `OPENAI_API_KEY`, model via `AIGOV_OPENAI_MODEL`) | none |
| `claude` | Anthropic Claude API (hosted; `ANTHROPIC_API_KEY`, model via `AIGOV_ANTHROPIC_MODEL`) | none |

Hosted APIs are optional and send (sanitized) text outside your network. The privacy guard still runs first,
and hosted presets only accept text up to UNCLASSIFIED. Check your department's policy before choosing one.

```bash
scripts/serve-model.sh list            # the choices
scripts/serve-model.sh qwen14b &       # serve one (each preset has its own port)
export AIGOV_LLM_MODE=remote           # then pick it in the web app: Assurance > AI model (platform admin)
                                       # or fix it on the server: AIGOV_LLM_PRESET=qwen14b

# evaluation: one model, or several side by side (writes backend/eval/model-comparison.md)
scripts/real-llm-eval.sh               # default 8b
scripts/real-llm-eval.sh 8b qwen14b qwen32b

# any other model: AIGOV_LLM_PRESET=custom AIGOV_LLM_MODEL=<id> AIGOV_LLM_BASE_URL=<url>/v1
# dry run without a GPU
cd backend && python -m eval.fake_llm_server --port 8009 &
AIGOV_LLM_MODE=remote AIGOV_LLM_PRESET=custom AIGOV_LLM_BASE_URL=http://localhost:8009/v1 AIGOV_LLM_MODEL=fake python -m eval.run_eval
```

Llama models are gated on Hugging Face: accept the licence and set `HF_TOKEN`. Every finding
records the model that produced it, and each model change is written to the audit log.

Every prompt passes through the privacy guard first. See `docs/privacy-guard.md`.

## Try the pilot scenarios

1. **Policy change (real).** As `admin`, open *Frameworks and intake*, choose *Official DADM 2025*,
   press *Compare and draft*, then *Approve all*. The platform finds 20 modified, 7 added and 4
   retired requirements. Notice, training and approval now apply from level I, so SYS-A (level I)
   gets new gaps and tickets. Each department gets its own impact run: as `reviewer` and as
   `goc-reviewer`, open *Change impact* and run the reassessment.
2. **Fix and auto-close.** As `owner`, open SYS-A and submit a notice. The control passes and its
   ticket closes by itself.
3. **Drift.** Run `test-systems/run_pilot.py`. In week 7 System C's fairness drops to about 0.60;
   in week 8 System B's groundedness drops. Alerts and tickets follow; week 10 fixes both and the
   tickets close.
4. **Review.** As `reviewer`, work the review queue. Low-confidence findings (for example SYS-B
   training evidence that contained personal data) wait for a person.
5. **Audit.** As `auditor`, trace any finding back to its policy clause and verify the hash chain.
6. **Fairness threshold.** As `approver`, open *Risk monitoring*. The threshold is a department
   parameter with its source; change it and the fairness controls are reassessed.
7. **Real systems.** As `goc-auditor`, open SYS-CBSA-CRES. Its findings come from the published AIA
   answers and peer review, and each trace points to the exact question. Open *GC AI Register
   (real data)* to search all 412 registered systems. Open the system registry to see all 39
   published AIAs.
8. **Escalation.** As `admin`, call `POST /tickets/escalate` (or schedule it hourly). Open tickets
   past their due date are raised to High, given a new due date, and an alert goes to the approver.

## Host the demo (Cloudflare, free)

One process serves the web app and the API (`uvicorn app.serve:site`), and a free Cloudflare Tunnel
puts it at https://assure.sipresk.ca. Step by step: [deploy/cloudflare/README.md](deploy/cloudflare/README.md).

## Licence

MIT. See [LICENSE](LICENSE).
