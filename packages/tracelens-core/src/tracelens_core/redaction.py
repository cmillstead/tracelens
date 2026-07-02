"""PII redaction detectors. Spec: SPEC_5 §15 (freeze redaction profiles), SPEC_7 §24 (compliance).

Redaction profiles applied at freeze time (SPEC_5 §15): `none` (unchanged) | `standard`
(PII detectors applied to string leaves, matched substrings replaced with a redaction marker)
| `strict` (every string leaf replaced by a digest+length descriptor; structure-only bundles
support timing/cost experiments, not prompt edits). All functions here are pure — the input
value is never mutated. Digests use `tracelens_core.canonical` exclusively (CLAUDE.md rule 8:
never write a second canonicalizer).
"""

from __future__ import annotations

import re
from typing import Any

from tracelens_core import canonical

DETECTORS = ("email", "phone", "ssn", "card")

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9][A-Za-z0-9._%+\-]*@"
    r"[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+\b"
)

# North American (NANP, optionally +1) and loose E.164 (+<country><7-14 digits>).
_PHONE_RE = re.compile(
    r"(?<![\w@.])"
    r"(?:"
    r"\+1[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}"  # +1 NANP
    r"|\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4}"  # (NPA) NXX-XXXX
    r"|\d{3}[\s.-]\d{3}[\s.-]\d{4}"  # NPA-NXX-XXXX (separators required)
    r"|\+[1-9]\d{1,3}[\s.-]?\d{4,14}"  # loose E.164
    r")"
    r"(?![\w])"
)

# SSN: AAA-GG-SSSS with area not 000/666/9xx, group not 00, serial not 0000.
_SSN_RE = re.compile(r"(?<!\d)(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?!\d)")

# Card: 13-19 digits, optionally grouped with spaces or hyphens.
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def _luhn_valid(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _find_email(s: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _EMAIL_RE.finditer(s)]


def _find_phone(s: str) -> list[tuple[int, int]]:
    spans = []
    for m in _PHONE_RE.finditer(s):
        text = m.group(0)
        digits = re.sub(r"\D", "", text)
        # Plain "NPA-NXX-XXXX" pattern already requires separators; loose E.164 branch
        # requires a leading '+'. Reject anything that isn't plausibly a phone number
        # (too few digits after stripping punctuation, e.g. bare 10-digit runs handled
        # by requiring separators/`+` in the regex itself).
        if len(digits) < 7:
            continue
        spans.append((m.start(), m.end()))
    return spans


def _find_ssn(s: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _SSN_RE.finditer(s)]


def _find_card(s: str) -> list[tuple[int, int]]:
    spans = []
    for m in _CARD_RE.finditer(s):
        digits = re.sub(r"[ -]", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_valid(digits):
            spans.append((m.start(), m.end()))
    return spans


_FINDERS = {
    "email": _find_email,
    "phone": _find_phone,
    "ssn": _find_ssn,
    "card": _find_card,
}

# Detector precedence when spans overlap (earlier wins ties at the same start position).
_DETECTOR_ORDER = ("email", "ssn", "card", "phone")


def _redact_string(s: str) -> tuple[str, list[str]]:
    """Find all detector matches in `s`, resolve overlaps, and replace with markers.

    Returns (redacted_string, detector_names_matched) in left-to-right order of application.
    """
    spans: list[tuple[int, int, str]] = []
    for detector in _DETECTOR_ORDER:
        for start, end in _FINDERS[detector](s):
            spans.append((start, end, detector))

    if not spans:
        return s, []

    # Sort by start, then prefer longer matches, then by detector precedence order.
    order_index = {name: i for i, name in enumerate(_DETECTOR_ORDER)}
    spans.sort(key=lambda sp: (sp[0], -(sp[1] - sp[0]), order_index[sp[2]]))

    selected: list[tuple[int, int, str]] = []
    last_end = -1
    for start, end, detector in spans:
        if start < last_end:
            continue  # overlaps a previously selected (higher-precedence/longer) span
        selected.append((start, end, detector))
        last_end = end

    out_parts = []
    cursor = 0
    matched: list[str] = []
    for start, end, detector in selected:
        out_parts.append(s[cursor:start])
        out_parts.append(f"<redacted:{detector}>")
        matched.append(detector)
        cursor = end
    out_parts.append(s[cursor:])
    return "".join(out_parts), matched


def _json_path_child(base: str, key: Any) -> str:
    if isinstance(key, int):
        return f"{base}[{key}]"
    return f"{base}.{key}"


def _walk_standard(value: Any, path: str, redactions: list[dict]) -> Any:
    if isinstance(value, dict):
        return {
            k: _walk_standard(v, _json_path_child(path, k), redactions) for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            _walk_standard(v, _json_path_child(path, i), redactions) for i, v in enumerate(value)
        ]
    if isinstance(value, str):
        redacted, matched = _redact_string(value)
        for detector in matched:
            redactions.append({"json_path": path, "detector": detector})
        return redacted
    return value


def _walk_strict(value: Any, path: str, redactions: list[dict]) -> Any:
    if isinstance(value, dict):
        return {k: _walk_strict(v, _json_path_child(path, k), redactions) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk_strict(v, _json_path_child(path, i), redactions) for i, v in enumerate(value)]
    if isinstance(value, str):
        digest_hex = canonical.digest_json(value).hex()
        redactions.append({"json_path": path, "detector": "strict"})
        return {"__digest__": digest_hex, "__len__": len(value)}
    # numbers/bools/None kept as-is
    return value


def apply_profile(value_json: object, profile: str) -> tuple[object, list[dict]]:
    """Returns (redacted_value, redactions). profile: none|standard|strict.

    Pure: never mutates `value_json`. `json_path` entries use JSONPath syntax rooted at
    `$` (e.g. `$.a.b[2]`).
    """
    if profile == "none":
        return value_json, []
    if profile == "standard":
        redactions: list[dict] = []
        redacted = _walk_standard(value_json, "$", redactions)
        return redacted, redactions
    if profile == "strict":
        redactions = []
        redacted = _walk_strict(value_json, "$", redactions)
        return redacted, redactions
    raise ValueError(f"unknown redaction profile: {profile!r}")
