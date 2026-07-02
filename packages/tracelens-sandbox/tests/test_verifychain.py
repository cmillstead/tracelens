"""Digest-chain verification. Spec: SPEC_5 §16.5 + A-R1.13."""

from tracelens_sandbox.contracts import DivergenceKind, LedgerKey
from tracelens_sandbox.verifychain import Chain, ChainEntry, ChainTail, compare

K = lambda i: LedgerKey("tool:x", ("main",), i)  # noqa: E731


def entry(i, inp=b"i", out=b"o"):
    return ChainEntry(K(i), inp, out)


def chain(n=3, **tail):
    return Chain(
        [entry(i) for i in range(n)],
        ChainTail(
            **{
                **dict(
                    write_digests=(b"w",), final_output_digest=b"F", final_checkpoint_digest=b"C"
                ),
                **tail,
            }
        ),
    )


def test_identical_chains_verify():
    r = compare(chain(), chain())
    assert r.ok and r.boundary_calls_checked == 3
    assert r.final_output_digest_match and r.write_digests_match


def test_live_run_too_short():
    r = compare(chain(3), Chain(chain(2).entries, chain().tail))
    assert not r.ok and r.first_divergence.kind == DivergenceKind.LEDGER_MISS
    assert r.boundary_calls_checked == 2


def test_live_run_too_long():
    r = compare(chain(2), Chain(chain(3).entries, chain().tail))
    assert not r.ok and "beyond the recording" in r.first_divergence.detail


def test_order_divergence_pinpoints_first():
    live = chain()
    live.entries[1], live.entries[2] = live.entries[2], live.entries[1]
    r = compare(chain(), live)
    assert not r.ok and r.boundary_calls_checked == 1
    assert "order diverged" in r.first_divergence.detail


def test_input_mismatch():
    live = chain()
    live.entries[1] = ChainEntry(K(1), b"DIFFERENT", b"o")
    r = compare(chain(), live)
    assert not r.ok and r.first_divergence.kind == DivergenceKind.INPUT_MISMATCH
    assert "nondeterminism" in r.first_divergence.detail


def test_output_mismatch_is_harness_bug():
    live = chain()
    live.entries[0] = ChainEntry(K(0), b"i", b"DIFFERENT")
    r = compare(chain(), live)
    assert not r.ok and "harness bug" in r.first_divergence.detail


def test_tail_write_divergence():
    r = compare(chain(), chain(write_digests=(b"OTHER",)))
    assert not r.ok and r.boundary_calls_checked == 3
    assert "write digests" in r.first_divergence.detail
    assert r.final_output_digest_match


def test_tail_checkpoint_divergence():
    r = compare(chain(), chain(final_checkpoint_digest=b"X"))
    assert not r.ok and "final checkpoint" in r.first_divergence.detail
