# Real data in the platform

The platform now runs on official Government of Canada sources, next to the fake demo systems.
Sources and licences are listed in `backend/seed/official/SOURCES.md`.

## What is real

| Part | Real source | How it is used |
|---|---|---|
| DADM requirements | Official TBS XML, 2019 original and June 2025 text | `app/importers/dadm_xml.py` reads section 6 and Appendix C. Each clause becomes one requirement version. The lowest level at which Appendix C sets a requirement is added as a sentence ("Appendix C: this applies from impact level II and up"). |
| Policy change | The real June 24, 2025 amendment | Seeding loads 2019. Loading the official 2025 text replays the real change: 20 modified, 7 added, 4 retired, and peer review renumbered from 6.3.4 to 6.3.7 (followed by stable keys in `catalog.yaml`). |
| Systems | All 39 published AIAs we could find (11 departments): 2 full exports (IRCC work permits, CBSA CRES) and 37 from a public corpus | `app/importers/aia.py` reads the answers, recomputes the impact level with the AIA tool's own rules, and turns yes/no answers that match DADM controls into evidence pointing to the question. Questions are found by wording, so all tool versions (v0.9 to v1.0.1) work. Facts from the CBSA peer review are added by hand in `seed/official/systems.yaml`. All sit in the `goc` tenant. 21 are linked to their GC AI Register row. |
| Fairness threshold | None in the DADM | Set per department as an operating parameter, with its source, by an approver. SSC uses 0.80, citing the four-fifths rule (29 CFR 1607.4(D)). A department with no value gets "Unable to determine", not a made-up number. |
| Register | GC AI Register, 412 rows | Loaded into a shared, read-only table. Searchable at *GC AI Register (real data)*. The two real systems are linked to their register rows (2526-IRCC-014, 2526-CBSA-ASFC-003). The register export uses the register's real column names. |

## What the real data shows

These are findings from published documents, not judgments about the departments.

| System | Control | Result | Why (source) |
|---|---|---|---|
| CBSA CRES | Documenting decisions | Partially met | AIA: the audit trail does not identify the system version per decision; no change log. |
| CBSA CRES | Bias testing before production | Partially met | Peer review: the face comparison model was not formally tested for bias; a study is planned 6 to 12 months after launch. |
| CBSA CRES | Data quality | Partially met | AIA: how data quality issues were fixed is not documented. |
| CBSA CRES | Peer review | Met | ESDC peer review published with CBSA's response. |
| IRCC work permits | Peer review | Unable to determine | No peer review in the files we hold. |
| IRCC work permits | Data governance (2025 text) | Partially met | AIA Q34: no Privacy Impact Assessment (a privacy needs assessment was done). |
| Both | Approval to operate (2025 text) | Unable to determine | Now required from level I; no evidence yet. |

## Things we learned from real data

- The AIA export stores answers as codes ("item1-2" = first choice, 2 points). The level is not in
  the file; it is in the results PDF. The API now says this clearly when a level is missing.
- The DADM text names classification levels ("data classified SECRET, TOP SECRET or PROTECTED C").
  The privacy guard used to treat that as a SECRET marking and blocked the clause. It now tells a
  mention in policy prose from a marking.
- The 2019 and 2025 texts number clauses differently, so comparing by clause number gives wrong
  pairs. Intake now compares by stable requirement key.
- The DADM sets no numeric fairness threshold. The 0.80 used for monitoring is an SSC operating
  parameter and is labelled as such.

## Test systems

SYS-A, SYS-B and SYS-C stay. They are the challenge's test bed: real software in `test-systems/`
that sends live metrics through the connector, trained on synthetic data with planted faults.
We cannot connect a real department's production system from here, so monitoring and drift are
shown on these. Their registry records and evidence are test fixtures and are labelled "Test
system". The made-up records SYS-D and SYS-X are gone.

## Real LLM

Nothing in this workspace can reach a GPU or a model download site, so the real-model run has to
happen on your own GPUs. Everything is ready:

- Models are presets in `backend/llm-models.yaml` (default Llama 3.1 8B; Qwen2.5 7B, 14B, 32B and
  Llama 3.1 70B AWQ). The platform admin switches model on the *AI model* page.
- `scripts/real-llm-eval.sh [model ...]` starts vLLM, runs a 7-question quick check (`eval/check_llm.py`),
  then runs the evaluation twice: with the Appendix C level
  stated (tests the pipeline) and with the Appendix C table only (tests whether the model can read
  the levels itself).
- The remote path is tested end to end against a stand-in server (`eval/fake_llm_server.py`):
  privacy guard, retries, answer clean-up and voting all work.

## French DADM

The importer reads French TBS XML with the same rules, adds French clause text to each
requirement, and checks that the English and French texts give the same Appendix C level (a
mismatch lowers the draft confidence and is flagged). The French 2025 text is loaded: all 27
clauses and every Appendix C level match the English. The French 2019 text is still missing.

## Limits

- Assessments of the real systems use only what is published. A department would add its own
  evidence, so "unable to determine" often means "not in public documents".
- The mock LLM judges evidence with keywords and simple negation. Results must be confirmed with a
  real model (see `trl5-validation-plan.md`).
- The French 2019 DADM text is not in the repo yet.
