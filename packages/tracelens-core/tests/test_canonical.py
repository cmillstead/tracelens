"""Canonicalization/digest stability — the replay ledger depends on these properties.
Spec: SPEC_2 §7.3 (Gap 10); acceptance per SPEC_7 §27.1.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tracelens_core import canonical

json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(min_value=-(2**53) + 1, max_value=2**53 - 1)
    | st.text(max_size=64),
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=16), children, max_size=4)
    ),
    max_leaves=20,
)


@given(json_values)
def test_canonicalize_deterministic(v):
    assert canonical.canonicalize(v) == canonical.canonicalize(v)


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=8),
        st.integers(min_value=-(2**53) + 1, max_value=2**53 - 1),
        min_size=2,
        max_size=6,
    )
)
def test_key_order_irrelevant(d):
    reordered = dict(reversed(list(d.items())))
    assert canonical.canonicalize(d) == canonical.canonicalize(reordered)


@given(json_values)
def test_digest_stable_32_bytes(v):
    dg = canonical.digest_json(v)
    assert len(dg) == 32
    assert dg == canonical.digest_json(v)


def test_integers_outside_ijson_domain_rejected():
    # JCS (RFC 8785) only covers the I-JSON integer domain. SDK callers must
    # serialize larger ints as strings BEFORE capture; silent precision loss is
    # forbidden (CLAUDE.md rule 6 spirit).
    import rfc8785

    with pytest.raises(rfc8785.IntegerDomainError):
        canonical.canonicalize(2**53)


def test_cas_path_derives_from_digest_only():
    d = canonical.digest(b"hello")
    p = canonical.cas_path(d)
    assert p == f"sha2/{d.hex()[:2]}/{d.hex()[2:4]}/{d.hex()}"


def test_thresholds_are_spec_values():
    # SPEC_2 §7.3 / CLAUDE.md key numbers. If you're changing these, you're wrong.
    assert canonical.CAS_THRESHOLD_BYTES == 4 * 1024
    assert canonical.BLOB_CAP_BYTES == 128 * 1024 * 1024
