# TRL 5 evaluation report

Policy change: official DADM 2019 text to the June 24, 2025 amendment (TBS XML).
Systems: four fake demo systems (SSC) and two real systems from published AIA results (IRCC, CBSA).

LLM mode: `mock`

| Measure | Result | Target | Pass |
|---|---|---|---|
| rule to control agreement | 1.00 | 0.85 | yes |
| impact recall | 1.00 | 0.95 | yes |
| impact precision | 1.00 | 0.80 | yes |
| planted gaps detected | 1.00 | 1.00 | yes |
| trace complete | 1.00 | 1.00 | yes |
| high conf correct | 1.00 | 0.90 | yes |

Impact pairs (system, control) flagged: 182
Rule change to full reassessment: 0.9 s (target: under 1 day)
Metric breach to ticket: 0.74 s (target: under 1 hour)
Audit chain intact: True

## Tickets

- ITSM-20878 SYS-B: CTL-PERF: Met to Not met (closed)
- ITSM-20877 SYS-C: CTL-BIAS: Met to Not met (closed)
- ITSM-20874 SYS-B: CTL-APPROVAL: Not applicable to Unable to determine (open)
- ITSM-20873 SYS-A: CTL-TRAIN: Not applicable to Unable to determine (open)
- ITSM-20872 SYS-A: CTL-NOTICE: Not applicable to Unable to determine (open)
- ITSM-20871 SYS-A: CTL-APPROVAL: Not applicable to Unable to determine (open)

## Notes

- none
