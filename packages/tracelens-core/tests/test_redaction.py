"""Redaction profiles. Spec: SPEC_5 §15 (freeze redaction profiles: none|standard|strict).
Every detector gets positive and negative fixtures; strict-mode digests are cross-checked
against tracelens_core.canonical directly (CLAUDE.md rule 8: never write a second canonicalizer).
"""

from __future__ import annotations

from tracelens_core import canonical, redaction

# --- profile: none -----------------------------------------------------------------------


def test_none_profile_unchanged_and_no_redactions():
    value = {"a": "email me at a@b.com", "b": [1, "call 415-555-1234"]}
    redacted, redactions = redaction.apply_profile(value, "none")
    assert redacted == value
    assert redactions == []


def test_none_profile_does_not_mutate_input():
    value = {"a": ["x", "y"]}
    original = {"a": ["x", "y"]}
    redaction.apply_profile(value, "none")
    assert value == original


# --- detector: email ----------------------------------------------------------------------


def test_email_positive():
    out, matched = redaction._redact_string("contact jane.doe+work@sub.example.co.uk now")
    assert matched == ["email"]
    assert "<redacted:email>" in out
    assert "jane.doe" not in out


def test_email_negative_no_tld_localhost():
    # "user@localhost" has no dot-separated TLD and must NOT be treated as an email.
    out, matched = redaction._redact_string("ssh into user@localhost please")
    assert matched == []
    assert out == "ssh into user@localhost please"


# --- detector: phone ----------------------------------------------------------------------


def test_phone_positive_nanp_variants():
    for text in ["415-555-2671", "(415) 555-2671", "+1 415-555-2671", "415.555.2671"]:
        out, matched = redaction._redact_string(f"call {text} now")
        assert matched == ["phone"], f"expected phone match for {text!r}"


def test_phone_positive_e164():
    out, matched = redaction._redact_string("reach +442071838750 for support")
    assert matched == ["phone"]


def test_phone_negative_bare_10_digit_run():
    # A bare 10-digit number with no separators/parens/plus is NOT confidently a phone number.
    out, matched = redaction._redact_string("order id 4155552671 was placed")
    assert matched == []
    assert out == "order id 4155552671 was placed"


# --- detector: ssn -------------------------------------------------------------------------


def test_ssn_positive():
    out, matched = redaction._redact_string("ssn: 219-09-9999")
    assert matched == ["ssn"]
    assert "<redacted:ssn>" in out


def test_ssn_negative_invalid_area_group_serial():
    for bad in [
        "000-12-3456",  # area 000
        "666-12-3456",  # area 666
        "912-12-3456",  # area 9xx
        "219-00-9999",  # group 00
        "219-09-0000",  # serial 0000
    ]:
        out, matched = redaction._redact_string(f"ssn {bad}")
        assert matched == [], f"expected no ssn match for {bad!r}"
        assert bad in out


# --- detector: card ------------------------------------------------------------------------


def test_card_positive_luhn_valid():
    # Well-known Luhn-valid test Visa number.
    out, matched = redaction._redact_string("card 4111 1111 1111 1111 on file")
    assert matched == ["card"]
    assert "<redacted:card>" in out


def test_card_negative_luhn_invalid():
    # Same as above with the last digit incremented -> fails Luhn -> must stay untouched.
    text = "card 4111-1111-1111-1112 on file"
    out, matched = redaction._redact_string(text)
    assert matched == []
    assert out == text


def test_card_negative_wrong_length_digit_run():
    # 13-digit run that is not Luhn-valid.
    text = "ref 1234567890123 misc"
    out, matched = redaction._redact_string(text)
    assert matched == []
    assert out == text


# --- standard profile: nested structures + json_path -----------------------------------------


def test_standard_profile_nested_json_paths():
    value = {
        "a": {"b": ["safe text", "email a@b.com here"]},
        "c": "call 415-555-2671",
    }
    redacted, redactions = redaction.apply_profile(value, "standard")

    assert redacted["a"]["b"][0] == "safe text"
    assert redacted["a"]["b"][1] == "email <redacted:email> here"
    assert redacted["c"] == "call <redacted:phone>"

    paths = {(r["json_path"], r["detector"]) for r in redactions}
    assert ("$.a.b[1]", "email") in paths
    assert ("$.c", "phone") in paths
    assert len(redactions) == 2


def test_standard_profile_does_not_mutate_input():
    value = {"a": ["email a@b.com"]}
    original = {"a": ["email a@b.com"]}
    redaction.apply_profile(value, "standard")
    assert value == original


def test_standard_profile_multiple_detectors_same_string():
    value = "contact a@b.com or 415-555-2671"
    redacted, redactions = redaction.apply_profile(value, "standard")
    assert "<redacted:email>" in redacted
    assert "<redacted:phone>" in redacted
    detectors = {r["detector"] for r in redactions}
    assert detectors == {"email", "phone"}
    assert all(r["json_path"] == "$" for r in redactions)


def test_standard_profile_leaves_numbers_and_bools_untouched():
    value = {"n": 42, "flag": True, "nothing": None}
    redacted, redactions = redaction.apply_profile(value, "standard")
    assert redacted == value
    assert redactions == []


# --- strict profile: digest+length, verified against canonical -------------------------------


def test_strict_profile_string_leaf_digest_and_len():
    value = {"secret": "hello world"}
    redacted, redactions = redaction.apply_profile(value, "strict")

    leaf = redacted["secret"]
    assert set(leaf.keys()) == {"__digest__", "__len__"}
    assert leaf["__len__"] == len("hello world")
    assert leaf["__digest__"] == canonical.digest_json("hello world").hex()

    assert redactions == [{"json_path": "$.secret", "detector": "strict"}]


def test_strict_profile_nested_and_non_string_leaves_kept():
    value = {"a": {"b": ["x", 5, True, None]}}
    redacted, redactions = redaction.apply_profile(value, "strict")

    assert redacted["a"]["b"][0] == {
        "__digest__": canonical.digest_json("x").hex(),
        "__len__": 1,
    }
    assert redacted["a"]["b"][1] == 5
    assert redacted["a"]["b"][2] is True
    assert redacted["a"]["b"][3] is None

    paths = {r["json_path"] for r in redactions}
    assert paths == {"$.a.b[0]"}
    assert all(r["detector"] == "strict" for r in redactions)


def test_strict_profile_does_not_mutate_input():
    value = {"a": "text"}
    original = {"a": "text"}
    redaction.apply_profile(value, "strict")
    assert value == original


def test_apply_profile_unknown_raises():
    import pytest

    with pytest.raises(ValueError):
        redaction.apply_profile({"a": "b"}, "bogus")
