# Real data in the platform

The platform now runs on official Government of Canada sources, next to the fake demo systems.
Sources and licences are listed in `backend/seed/official/SOURCES.md`.

## What is real

| Part | Real source | How it is used |
|---|---|---|
| DADM requirements | Official TBS XML, 2019 original and June 2025 text | `app/importers/dadm_xml.py` reads section 6 and Appendix C. Each clause becomes one requirement version. The lowest level at which Appendix C sets a requirement is added as a sentence ("Appendix C: this applies from impact level II and up"). |
| Policy change | The real June 24, 2025 amendment | Seeding loads 2019. Loading the official 2025 text replays the real change: 20 modified, 7 added, 4 retired, and peer review renumbered from 6.3.4 to 6.3.7 (followed by stable keys in `catalog.yaml`). |
| Systems | Two published AIAs (IRCC work permit triage, CBSA CRES/ReportIn) | `app/importers/aia.py` reads the AIA tool export. Yes/no answers that match DADM controls become evidence, each pointing to its question (`aia://file#field`). Facts from the CBSA peer review are added by hand in `seed/official/systems.yaml`. They sit in the `goc` tenant. |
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

## Limits

- Assessments of the real systems use only what is published. A department would add its own
  evidence, so "unable to determine" often means "not in public documents".
- The mock LLM judges evidence with keywords and simple negation. Results must be confirmed with a
  real model (see `trl5-validation-plan.md`).
- Only the English DADM text is loaded.
