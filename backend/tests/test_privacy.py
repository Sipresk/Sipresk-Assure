import pytest

from app.privacy import PrivacyBlocked, PrivacyGuard

KEY = "test-key-0123456789abcdef"
TEXT = ("Applicant: Marie Tremblay, born on 1988-04-12, SIN 046 454 286, email marie.t@example.ca, "
        "phone (613) 555-0142. Lives at 25 Rideau Street, Ottawa K1N 5Y1. UCI: 12-3456-7890. "
        "Passport AB123456. Card 4111 1111 1111 1111. Mrs. Hanieh Kashfi reviewed Project Lynx from 10.0.0.12.")


def guard(**kw):
    return PrivacyGuard(KEY, "ssc", sensitive_terms=["Project Lynx"], **kw)


def test_every_value_is_replaced():
    r = guard().sanitize(TEXT)
    for secret in ["Marie Tremblay", "1988-04-12", "046 454 286", "marie.t@example.ca", "555-0142", "25 Rideau Street",
                   "K1N 5Y1", "12-3456-7890", "AB123456", "4111", "Hanieh Kashfi", "Project Lynx", "10.0.0.12"]:
        assert secret not in r.text, secret
    assert set(r.counts) >= {"PERSON", "DOB", "SIN", "EMAIL", "PHONE", "ADDRESS", "POSTAL_CODE", "CLIENT_ID",
                             "PASSPORT", "CARD", "TERM", "IP"}


def test_restore_gives_back_original():
    r = guard().sanitize(TEXT)
    assert r.restore(r.text) == TEXT


def test_tokens_are_stable_and_case_insensitive_for_email():
    g = guard()
    a = g.sanitize("write to marie.t@example.ca").text
    b = g.sanitize("Write to MARIE.T@EXAMPLE.CA").text
    assert a.split()[-1] == b.split()[-1]


def test_tokens_depend_on_key_and_tenant():
    t1 = PrivacyGuard(KEY, "ssc").sanitize("a@b.ca").text
    t2 = PrivacyGuard(KEY + "x", "ssc").sanitize("a@b.ca").text
    t3 = PrivacyGuard(KEY, "other").sanitize("a@b.ca").text
    assert len({t1, t2, t3}) == 3


def test_luhn_prevents_false_sin():
    r = guard(block_on_residual=False).sanitize("Order 123 456 789 shipped")
    assert "SIN" not in r.counts


def test_classification_blocks_secret():
    with pytest.raises(PrivacyBlocked):
        guard().sanitize("SECRET: plan details")
    assert guard().sanitize("PROTECTED B memo").classification == "PROTECTED B"
    with pytest.raises(PrivacyBlocked):
        guard(max_level="PROTECTED A").sanitize("PROTECTED B memo")


def test_residual_check_blocks_unknown_long_numbers():
    with pytest.raises(PrivacyBlocked):
        guard().sanitize("reference 123456789012 attached")


def test_short_key_refused():
    with pytest.raises(ValueError):
        PrivacyGuard("short", "ssc")


def test_french_labels():
    r = guard().sanitize("Nom : Jean Roy, né le 3 mars 1975, numéro de dossier : AB-778812")
    assert "Jean Roy" not in r.text and "AB-778812" not in r.text and "1975" not in r.text


def test_policy_mention_of_levels_is_not_a_marking():
    g = guard()
    txt = "Releasing source code unless the source code is processing data classified SECRET, TOP SECRET or PROTECTED C."
    assert g.classify(txt) == "UNCLASSIFIED"
    assert g.classify("PROTECTED B\nBriefing note") == "PROTECTED B"
