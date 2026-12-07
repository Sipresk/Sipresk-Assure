# TRL 5 evaluation report

Policy change: official DADM 2019 text to the June 24, 2025 amendment (TBS XML).
Systems: three test systems (SSC) and 39 real systems from published AIAs (11 departments).

LLM mode: `mock`

Model: `mock-rules-1`, samples per question: 3, Appendix C given as: `level`

| Measure | Result | Target | Pass |
|---|---|---|---|
| rule to control agreement | 1.00 | 0.85 | yes |
| impact recall | 1.00 | 0.95 | yes |
| impact precision | 1.00 | 0.80 | yes |
| planted gaps detected | 1.00 | 1.00 | yes |
| trace complete | 1.00 | 1.00 | yes |
| high conf correct | 1.00 | 0.90 | yes |

Impact pairs (system, control) flagged: 1228
Rule change to full reassessment: 3.74 s (target: under 1 day)
Metric breach to ticket: 0.77 s (target: under 1 hour)
Audit chain intact: True

## Tickets

- ITSM-20947 SYS-B: CTL-PERF: Met to Not met (closed)
- ITSM-20946 SYS-C: CTL-BIAS: Met to Not met (closed)
- ITSM-20874 SYS-B: CTL-APPROVAL: Not applicable to Unable to determine (open)
- ITSM-20873 SYS-A: CTL-TRAIN: Not applicable to Unable to determine (open)
- ITSM-20872 SYS-A: CTL-NOTICE: Not applicable to Unable to determine (open)
- ITSM-20871 SYS-A: CTL-APPROVAL: Not applicable to Unable to determine (open)

## Notes

- none
