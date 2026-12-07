"""Privacy guard: find personal and sensitive data and replace it before any text reaches an LLM.

How it works
------------
1. Detect. Regular expressions find candidate values (email, phone, SIN, card number, postal code,
   IP address, dates of birth, passport, client IDs, street addresses, titled names, and any terms
   the tenant marks as sensitive). Numbers with a checksum (SIN, card) are confirmed with the Luhn
   check so random digit strings are not flagged.
2. Classify. Text marked SECRET or TOP SECRET is blocked. Text marked PROTECTED B or C is only sent
   if the configured LLM endpoint is approved for that level.
3. Replace. Each value becomes a token such as [EMAIL_7f3a9c21e0]. The token is a keyed hash:
   HMAC-SHA256(tenant key, tenant | type | normalized value). The same value always gives the same
   token inside one tenant, so the model can still tell that two mentions are the same person, but
   it cannot learn the value. Without the key, tokens cannot be linked or reversed.
4. Check again. A second, stricter scan looks for anything that still looks sensitive (long digit
   runs, @ signs). If something remains, the call is blocked.
5. Restore. The mapping from token to value lives only in memory for one call. It is used to put
   the real values back into the model's answer for the authorized user, then discarded.
6. Record. Only counts per type go to the audit log, never the values.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import unicodedata
from dataclasses import dataclass, field

LEVELS = {"UNCLASSIFIED": 0, "PROTECTED A": 1, "PROTECTED B": 2, "PROTECTED C": 3, "SECRET": 4, "TOP SECRET": 5}


class PrivacyBlocked(Exception):
    """Raised when text must not be sent to the model."""


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


@dataclass
class Detector:
    kind: str
    pattern: re.Pattern
    priority: int = 50
    validate: callable = None  # returns True if the match is real
    group: int = 0  # which regex group holds the value
    normalize: callable = None


@dataclass
class Span:
    start: int
    end: int
    kind: str
    value: str
    priority: int


@dataclass
class SanitizeResult:
    text: str
    mapping: dict[str, str] = field(default_factory=dict)  # token -> original (memory only)
    counts: dict[str, int] = field(default_factory=dict)
    classification: str = "UNCLASSIFIED"

    def restore(self, model_output: str) -> str:
        out = model_output
        for tok, val in self.mapping.items():
            out = out.replace(tok, val)
        return out

    def summary(self) -> str:
        return ", ".join(f"{k}={v}" for k, v in sorted(self.counts.items())) or "none"


_TITLE = r"(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof|M\.|Mme|Mlle)\.?"
_NAME = r"[A-ZÀ-Ý][a-zà-ÿ'\-]+(?:\s+[A-ZÀ-Ý][a-zà-ÿ'\-]+){0,2}"
_STREET_TYPES = (
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Crescent|Cres|Court|Crt|Lane|Way|Place|Pl"
    r"|rue|avenue|boulevard|chemin|ch|Rang)"
)

DEFAULT_DETECTORS: list[Detector] = [
    Detector("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), 90,
             normalize=lambda v: v.lower()),
    Detector("CARD", re.compile(r"\b(?:\d[ \-]?){12,18}\d\b"), 85,
             validate=lambda v: 13 <= len(_digits(v)) <= 19 and _luhn_ok(_digits(v)), normalize=_digits),
    Detector("SIN", re.compile(r"\b\d{3}[ \-]?\d{3}[ \-]?\d{3}\b"), 80,
             validate=lambda v: len(_digits(v)) == 9 and _luhn_ok(_digits(v)),
             normalize=_digits),
    Detector("PHONE", re.compile(r"(?<!\d)(?:\+?1[ .\-]?)?\(?\d{3}\)?[ .\-]?\d{3}[ .\-]?\d{4}(?!\d)"), 70,
             normalize=lambda v: _digits(v)[-10:]),
    Detector("POSTAL_CODE", re.compile(r"\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][ \-]?\d[ABCEGHJ-NPRSTV-Z]\d\b", re.IGNORECASE),
             65, normalize=lambda v: re.sub(r"[ \-]", "", v.upper())),
    Detector("IP", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"), 60),
    Detector("DOB", re.compile(
        r"(?i)\b(?:born(?: on)?|DOB|date of birth|date de naissance|né(?:e)? le)\s*[:\-]?\s*"
        r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{1,2},?\s+\d{4})"), 75, group=1),
    Detector("PASSPORT", re.compile(r"(?i)\b(?:passport|passeport)(?:\s+(?:no\.?|number|numéro))?\s*[:#]?\s*([A-Z]{2}\d{6})\b"),
             75, group=1, normalize=lambda v: v.upper()),
    Detector("CLIENT_ID", re.compile(
        r"(?i)\b(?:UCI|client ID|client number|file number|numéro de dossier|IUC|health card|carte santé|"
        r"account(?: number)?|compte)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{5,15})\b"), 72, group=1,
             validate=lambda v: any(c.isdigit() for c in v), normalize=lambda v: v.upper().replace("-", "")),
    Detector("ADDRESS", re.compile(r"\b\d{1,6}\s+(?:[A-ZÀ-Ý][\wÀ-ÿ'\-]*\s+){1,4}" + _STREET_TYPES + r"\b\.?"), 55),
    Detector("PERSON", re.compile(r"\b" + _TITLE + r"\s+(" + _NAME + r")"), 50, group=0),
    Detector("PERSON", re.compile(r"\b(?i:name|nom|applicant|demandeur|client)\s*[:\-]\s*(" + _NAME + r")"),
             50, group=1),
]

# Anything that still matches these after replacement is treated as a leak.
RESIDUAL = [
    re.compile(r"\b\d{9,}\b"),
    re.compile(r"\b\d{3}[ \-]\d{3}[ \-]\d{3,4}\b"),
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
]

_MARKING = re.compile(r"(?i)\b(TOP SECRET|SECRET|PROTECTED\s+[ABC])\b")
_MENTION = re.compile(r"(?i)\b(classified|classification (?:of|level)|such as|levels? (?:of|like))\b")


class PrivacyGuard:
    def __init__(self, hmac_key: str, tenant: str, sensitive_terms: list[str] | None = None,
                 max_level: str = "PROTECTED B", block_on_residual: bool = True,
                 detectors: list[Detector] | None = None):
        if not hmac_key or len(hmac_key) < 16:
            raise ValueError("The privacy HMAC key must be at least 16 characters.")
        self._key = hmac_key.encode()
        self.tenant = tenant
        self.max_level = max_level.upper()
        self.block_on_residual = block_on_residual
        self.detectors = list(detectors or DEFAULT_DETECTORS)
        for term in sensitive_terms or []:
            self.detectors.append(Detector("TERM", re.compile(r"(?i)\b" + re.escape(term) + r"\b"), 95,
                                           normalize=lambda v: v.lower()))

    def token(self, kind: str, value: str) -> str:
        msg = f"{self.tenant}|{kind}|{value}".encode()
        digest = hmac.new(self._key, msg, hashlib.sha256).hexdigest()[:10]
        return f"[{kind}_{digest}]"

    def classify(self, text: str) -> str:
        """Highest security marking in the text. A level named in prose about classification (for example
        "data classified SECRET, TOP SECRET or PROTECTED C" in a policy) is a mention, not a marking."""
        found = [m.group(1).upper() for m in _MARKING.finditer(text)
                 if not _MENTION.search(text[max(0, m.start() - 40):m.start()])]
        found = [re.sub(r"\s+", " ", f) for f in found]
        return max(found, key=lambda f: LEVELS.get(f, 0)) if found else "UNCLASSIFIED"

    def find(self, text: str) -> list[Span]:
        spans: list[Span] = []
        for d in self.detectors:
            for m in d.pattern.finditer(text):
                s, e = (m.start(d.group), m.end(d.group)) if d.group else (m.start(), m.end())
                val = text[s:e]
                if d.validate and not d.validate(val):
                    continue
                spans.append(Span(s, e, d.kind, val, d.priority))
        # keep the strongest span where spans overlap (higher priority, then longer)
        spans.sort(key=lambda x: (-x.priority, -(x.end - x.start)))
        chosen: list[Span] = []
        for sp in spans:
            if all(sp.end <= c.start or sp.start >= c.end for c in chosen):
                chosen.append(sp)
        return sorted(chosen, key=lambda x: x.start)

    def sanitize(self, text: str) -> SanitizeResult:
        text = unicodedata.normalize("NFC", text)
        level = self.classify(text)
        if LEVELS.get(level, 0) > LEVELS.get(self.max_level, 2):
            raise PrivacyBlocked(f"Text is marked {level}; the LLM endpoint is approved only up to {self.max_level}.")
        res = SanitizeResult(text="", classification=level)
        out, pos = [], 0
        norm_of = {d.kind: d.normalize for d in self.detectors}
        for sp in self.find(text):
            fn = norm_of.get(sp.kind)
            norm = fn(sp.value) if fn else sp.value.strip()
            tok = self.token(sp.kind, norm)
            res.mapping.setdefault(tok, sp.value)
            res.counts[sp.kind] = res.counts.get(sp.kind, 0) + 1
            out.append(text[pos:sp.start])
            out.append(tok)
            pos = sp.end
        out.append(text[pos:])
        res.text = "".join(out)
        if self.block_on_residual:
            for rx in RESIDUAL:
                m = rx.search(res.text)
                if m:
                    raise PrivacyBlocked(f"Possible personal data left after redaction near position {m.start()}.")
        return res
