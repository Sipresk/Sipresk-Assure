# TRL 5 validation plan

**Goal:** show that the components work together in a relevant environment: real-format inputs,
real database, real test AI systems, a real LLM served in Canada, and measured results.

## What "relevant environment" means here

| Part | TRL 5 setting |
|---|---|
| Hosting | Canadian-hosted test environment (SSC test space if available, otherwise a Canadian cloud region or university cluster) |
| Database | PostgreSQL 16 |
| LLM | Open-weight model served with vLLM on GPUs in Canada; no data leaves the country |
| Policy input | Official DADM text, 2019 and June 2025 (loaded from TBS XML); Policy on Service and Digital still to add |
| AIA input | Real published AIA results from the Open Government Portal |
| Governed systems | Test systems A, B, C (this repo); a real SSC system if SSC can share one |
| Users | Project team in each role; at least one policy expert as reviewer |

## Steps

1. **Reference answers.** Two policy experts convert the official DADM into requirements
   independently (min level, languages, thresholds, generative-only, evidence type) and agree a
   single answer set. Store it in `backend/eval/gold.yaml`. Also write the expected impact of a
   realistic amendment.
2. **Real LLM run.** Set `AIGOV_LLM_MODE=remote` and run `python -m eval.run_eval`. Repeat with
   2 to 3 models and record agreement, cost and time.
3. **Real AIA files.** Import 10 to 20 published AIA results; confirm the JSON reader
   (`registry.parse_aia`) handles the official export layout.
4. **Pilot weeks.** Run the test systems weekly (`run_pilot.py`) with their planted faults.
5. **Audit walk.** An auditor traces 20 random findings and verifies the hash chain.
6. **Privacy test.** Run a set of real-style evidence texts (French and English) through the
   privacy guard; a person checks every output for missed personal data. Record the miss rate.

## Targets

| Measure | Target |
|---|---|
| Rule-to-control agreement with experts | 85% or more |
| Impact recall | 95% or more |
| Impact precision | 80% or more |
| Planted gaps detected | all |
| Findings with complete trace | 100% |
| High-confidence findings that are correct | 90% or more |
| Rule change to full reassessment | under 1 day |
| Metric breach to ticket | under 1 hour |
| Personal data missed by the privacy guard | 0 in the test set (any miss is fixed and re-tested) |

## Current results (mock LLM)

Run `python -m eval.run_eval`. The run now uses the official DADM texts (2019 to June 2025) and two
real systems from published AIAs. With the mock LLM every target is met (1,228 system-control pairs
flagged by the 2025 change, recall and precision 1.00). Two cautions: the Appendix C levels are read
by a rule-based parser and stated in the clause text, so the mock only has to read them; and the
mock judges evidence with keywords. **The TRL 5 claim still needs the run with a real model
(`scripts/real-llm-eval.sh`, `table` mode in particular), and the gold set confirmed by two policy
experts.**
