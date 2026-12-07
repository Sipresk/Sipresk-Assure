# AI Governance Platform (TRL 5 build)

A platform that keeps an inventory of AI systems, checks each one against Canadian rules
(DADM, AIA, Policy on Service and Digital, AI Strategy, AI ethics), and when a rule or a metric
changes, finds the affected systems and reassesses them. Every result is explained, traceable,
auditable and reviewed by a person.

Built for the Shared Services Canada (SSC) AI governance challenge.

> **Status:** TRL 5 build. Works end to end with real code, a real database and real test AI
> systems. The LLM runs in mock mode by default; point it at an OpenAI-compatible endpoint
> (for example vLLM on your own GPUs) for the real evaluation.
>
> **Real data:** the DADM requirements come from the official TBS text (2019 original and the June
> 2025 amendment), all 39 published AIAs (11 departments) are loaded as real systems with their
> impact level recomputed by the AIA tool's own rules, and the full GC AI Register (412 systems) is
> searchable. SYS-A, SYS-B and SYS-C are the challenge's test systems (running software, synthetic
> data). See `docs/real-data.md` and `backend/seed/official/SOURCES.md`.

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
pytest -q                    # 35 tests: privacy, intake, real data, LLM remote path, flows, RBAC, tenants, audit, tickets
python -m eval.run_eval      # TRL 5 measures against eval/gold.yaml -> eval/report.md
```

### Use a real LLM

```bash
# on a GPU machine in Canada, from the repo root (starts vLLM, runs the evaluation twice)
MODEL=meta-llama/Llama-3.1-8B-Instruct TP=1 scripts/real-llm-eval.sh
# reports: backend/eval/report-<model>-level.md and report-<model>-table.md

# dry run of the same remote path without a GPU
cd backend && python -m eval.fake_llm_server --port 8009 &
AIGOV_LLM_MODE=remote AIGOV_LLM_BASE_URL=http://localhost:8009/v1 AIGOV_LLM_MODEL=fake python -m eval.run_eval
```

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

## Licence

To be decided by the project team.
