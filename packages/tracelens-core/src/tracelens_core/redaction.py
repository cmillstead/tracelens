"""PII redaction detectors. Spec: SPEC_7 §24 (compliance), SPEC_5 §15 (freeze profiles).

S1.2 TODO: implement detectors (email/phone/ssn/card) + JSONPath rule application.
Redactions are recorded as deliberate holes on Value (SPEC_2 §7.3) so replay knows.
"""

from __future__ import annotations

DETECTORS = ("email", "phone", "ssn", "card")


def apply_profile(value_json: object, profile: str) -> tuple[object, list[dict]]:
    """Returns (redacted_value, redactions). profile: none|standard|strict."""
    raise NotImplementedError("S1.2 — implement per SPEC_5 §15 / SPEC_7 §24")
