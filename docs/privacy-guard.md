# Privacy guard: replacing personal and sensitive data before any LLM call

Code: `backend/app/privacy/guard.py`. Tests: `backend/tests/test_privacy.py`.
Every call in `backend/app/llm/gateway.py` goes through it. There is no other path to the model.

## Steps

1. **Detect.** Patterns find: names after a title or a label (Name:, Applicant:, Nom :), email,
   phone, Social Insurance Number, card number, Canadian postal code, IP address, date of birth
   (when labelled), passport number, client or file numbers (UCI, file number, health card,
   account), street addresses, and tenant-defined sensitive terms (for example project code names).
   SIN and card numbers must pass the Luhn checksum, so random digits are not flagged.
2. **Classify.** Security markings are read. SECRET and TOP SECRET are always blocked. PROTECTED B
   or C is sent only if the endpoint is approved for that level (`AIGOV_LLM_MAX_CLASSIFICATION`).
3. **Replace with a keyed hash.** Each value becomes `[TYPE_xxxxxxxxxx]`, where the 10 hex
   characters are the start of `HMAC-SHA256(key, tenant | type | normalized value)`.
   - Same value, same token, inside one tenant: the model can still see that two mentions are the
     same person, without learning who.
   - Different tenant or different key: different token, so tokens cannot be linked across departments.
   - Values are normalized first (lower-case email, digits only for numbers), so `MARIE@X.CA` and
     `marie@x.ca` get the same token.
   - Without the key, a token cannot be reversed or matched against a list of guesses, which a plain
     SHA-256 would allow.
4. **Check again.** A stricter scan looks for anything left that looks like personal data (9 or more
   digits in a row, digit groups, an @ address). If found, the call is blocked.
5. **Restore.** The token-to-value map exists only in memory for the one call. It puts real values
   back into the model's answer for the authorized user, then it is dropped. It is never stored or logged.
6. **Record.** Only counts per type (for example `EMAIL=1, PERSON=2`) are stored with the finding.

If the guard blocks a call, the finding becomes **unable to determine** with confidence 0, and a
person must review the evidence.

## The key

- Set `AIGOV_PRIVACY_HMAC_KEY` from a secret store; at least 16 characters, 32 or more random bytes recommended.
- Use a different key per environment. Rotating the key changes all tokens; that is fine because tokens are never stored long term.

## Limits (be honest about these in the proposal)

- Pattern-based detection misses names that appear without a title or label. For TRL 6, add a
  named-entity model running locally (for example a French and English NER model) as an extra detector.
- Free-text addresses without a street type, and rare ID formats, may be missed. The residual check
  catches long numbers but not every format.
- The guard protects what goes to the model. Evidence files themselves stay in the source system;
  only references and hashes are stored.

## Try it

Web app: *Privacy guard* (as `admin`). API: `POST /privacy/preview` with `{"text": "..."}`.
