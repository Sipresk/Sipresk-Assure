# Corpus of published AIAs

Files: `aia_catalogue.csv` (39 published AIAs, with published raw score, mitigation score and
level), `aia_answers.jsonl` (multiple-choice answers of the 32 AIAs that have machine-readable
answers) and `SOURCES.csv` (URL and SHA-256 of each original file on open.canada.ca).

Source: aia-prefill-canada v1.0.1 by Jonathas Wilbur Ferreira, https://github.com/jhowilbur/aia-prefill-canada,
DOI 10.5281/zenodo.24373958. The selection and derived columns are under CC BY 4.0. The answers
come from AIAs published on open.canada.ca and contain information licensed under the Open
Government Licence - Canada. Use of the data does not imply endorsement by the Government of Canada.

The corpus keeps only multiple-choice answers (no free text, no names). We checked it against the
two original exports we hold (IRCC work permits, CBSA CRES): all 74 answers match in both.
Our own scorer reproduces the published raw score and level for 30 of the 32; the platform uses
the published level and records any difference.
