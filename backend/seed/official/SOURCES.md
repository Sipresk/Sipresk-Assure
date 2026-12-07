# Official sources

Files in this folder are real Government of Canada publications, saved unchanged. They were
downloaded by the project team and attached; the platform reads them as they are.

| File | What it is | Where it comes from |
|---|---|---|
| `dadm-2025-06-24-en.xml` | Directive on Automated Decision-Making, text in force since June 24, 2025 (TBS document 32592, XML version 4) | https://www.tbs-sct.canada.ca/pol/doc-eng.aspx?id=32592 (XML view) |
| `dadm-2019-archived-2023-04-24-en.xml` | The original 2019 text of the same directive (XML version 1), archived on April 24, 2023. This is **not** the 2023 amended text. | https://www.tbs-sct.canada.ca/pol/doc-eng.aspx?id=32746 (archived versions) |
| `gc-ai-register-2026-04.csv` | GC AI Register (MVP), 412 systems, bilingual, 24 columns | Open Government Portal dataset `fcbc0200-79ba-4fa4-94a6-00e32facea6b` |
| `aia/ircc-work-permit-triage-2023.json` | AIA tool export: IRCC automated triage and positive eligibility of in-Canada work permit applications (impact level 2) | Open Government Portal, AIA collection |
| `aia/cbsa-cres-reportin-en.json`, `aia/cbsa-cres-reportin-fr.json` | AIA tool export: CBSA Client Reporting and Engagement System (CRES) / ReportIn (impact level 2) | Open Government Portal, AIA collection |
| `peer-review/cbsa-cres-peer-review-en.pdf`, `-fr.pdf` | Peer review of CRES by ESDC's Data Science Division, with CBSA's response | Open Government Portal, AIA collection |

Notes

- The AIA JSON export does not store the impact level or scores. We copied them from the results
  PDFs (IRCC: level 2, score 52, mitigation 35; CBSA: level 2, score 63, mitigation 31) into
  `systems.yaml`.
- Open Government Portal data is under the Open Government Licence - Canada. TBS policy text is
  reproduced for non-commercial use; check the Canada.ca terms before any commercial reuse.
- French versions of the DADM are available at `doc-fra.aspx?id=32592`. They are not loaded yet.
