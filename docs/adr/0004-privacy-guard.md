# 0004 Keyed hashing (HMAC-SHA256) for personal data before LLM calls

**Decision.** Replace detected personal and sensitive values with `[TYPE_hmac10]` tokens, keyed per
deployment and tenant, before any text reaches a model. Restore values in memory only.

**Why not plain SHA-256?** Plain hashes of short values (phone numbers, SINs) can be reversed by
trying all values. A secret key stops that and stops linking across tenants.

**Why not delete the values?** Stable tokens keep meaning: the model can tell that two mentions are
the same person, which matters for judging evidence.
