# Test AI systems

Three small but real AI systems used as governed subjects in the TRL 5 pilot. They are test tools,
not part of the platform. Each has a planted fault so we can check that the platform catches it.

| System | What it does | Planted fault | Reports |
|---|---|---|---|
| A `system_a_ticket_classifier.py` | TF-IDF + logistic regression sorts service desk tickets (EN/FR) | Little French training data | accuracy, language parity ratio |
| B `system_b_knowledge_assistant.py` | Retrieval over a bilingual knowledge base; optional LLM answer | Outdated document added in weeks 8 and 9 | groundedness, answer quality parity |
| C `system_c_eligibility.py` | Gradient boosting pre-screen on synthetic applicants | Learned from biased history in one region; drift from week 7; retrained in week 10 | accuracy, disparate impact ratio |

```bash
pip install -e ../connector-sdk scikit-learn numpy
python run_pilot.py --api http://localhost:8000 --weeks 7 8 9 10
```

The demo connector keys (`dev-connector-sys-a` and so on) are created by the seed and are for local use only.
