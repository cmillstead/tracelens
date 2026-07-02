"""Verification digest chain — A-R1.13.

"Byte-match" means the FULL chain: every boundary call's input AND output
digest, in ledger order, plus memory/state write digests and the final
checkpoint digest — not merely the final output. Pure comparison module; the
harness records the live run's chain and hands both here.

A verification failure is an SDK bug or a score-honesty bug, never absorbed
(CLAUDE.md rule 7). The report pinpoints the FIRST divergence — everything
after it is noise caused by it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tracelens_sandbox.contracts import (
    Divergence,
    DivergenceKind,
    LedgerKey,
    ReplayPolicy,
    VerifyReport,
)


@dataclass(frozen=True)
class ChainEntry:
    key: LedgerKey
    input_digest: bytes
    output_digest: bytes


@dataclass(frozen=True)
class ChainTail:
    """Non-call state the chain also covers (A-R1.13)."""

    write_digests: tuple[bytes, ...] = ()  # memory/state writes, lamport order
    final_output_digest: bytes = b""
    final_checkpoint_digest: bytes = b""


@dataclass
class Chain:
    entries: list[ChainEntry] = field(default_factory=list)
    tail: ChainTail = field(default_factory=ChainTail)


def _diverge(
    kind: DivergenceKind, key: LedgerKey, rec: bytes | None, act: bytes | None, detail: str
) -> Divergence:
    return Divergence(
        kind=kind,
        key=key,
        recorded_input_digest=rec,
        actual_input_digest=act,
        policy_applied=ReplayPolicy.FAIL,
        detail=detail,
    )


def compare(recorded: Chain, live: Chain) -> VerifyReport:
    checked = 0
    for i, rec in enumerate(recorded.entries):
        if i >= len(live.entries):
            return VerifyReport(
                ok=False,
                boundary_calls_checked=checked,
                first_divergence=_diverge(
                    DivergenceKind.LEDGER_MISS,
                    rec.key,
                    rec.input_digest,
                    None,
                    f"live run ended after {len(live.entries)} calls; recorded has "
                    f"{len(recorded.entries)}",
                ),
            )
        liv = live.entries[i]
        if liv.key != rec.key:
            return VerifyReport(
                ok=False,
                boundary_calls_checked=checked,
                first_divergence=_diverge(
                    DivergenceKind.LEDGER_MISS,
                    rec.key,
                    rec.input_digest,
                    liv.input_digest,
                    f"call order diverged: expected {rec.key}, got {liv.key}",
                ),
            )
        if liv.input_digest != rec.input_digest:
            return VerifyReport(
                ok=False,
                boundary_calls_checked=checked,
                first_divergence=_diverge(
                    DivergenceKind.INPUT_MISMATCH,
                    rec.key,
                    rec.input_digest,
                    liv.input_digest,
                    "input digest mismatch (uncaptured nondeterminism upstream?)",
                ),
            )
        if liv.output_digest != rec.output_digest:
            return VerifyReport(
                ok=False,
                boundary_calls_checked=checked,
                first_divergence=_diverge(
                    DivergenceKind.INPUT_MISMATCH,
                    rec.key,
                    rec.output_digest,
                    liv.output_digest,
                    "output digest mismatch on ledger-served call — harness bug",
                ),
            )
        checked += 1

    if len(live.entries) > len(recorded.entries):
        extra = live.entries[len(recorded.entries)]
        return VerifyReport(
            ok=False,
            boundary_calls_checked=checked,
            first_divergence=_diverge(
                DivergenceKind.LEDGER_MISS,
                extra.key,
                None,
                extra.input_digest,
                "live run made calls beyond the recording",
            ),
        )

    writes_ok = recorded.tail.write_digests == live.tail.write_digests
    out_ok = recorded.tail.final_output_digest == live.tail.final_output_digest
    ckpt_ok = recorded.tail.final_checkpoint_digest == live.tail.final_checkpoint_digest
    report = VerifyReport(
        ok=writes_ok and out_ok and ckpt_ok,
        boundary_calls_checked=checked,
        final_output_digest_match=out_ok,
        final_checkpoint_digest_match=ckpt_ok,
        write_digests_match=writes_ok,
    )
    if not report.ok and report.first_divergence is None:
        what = (
            "write digests"
            if not writes_ok
            else "final output"
            if not out_ok
            else "final checkpoint"
        )
        report.first_divergence = _diverge(
            DivergenceKind.INPUT_MISMATCH,
            LedgerKey("workflow:__tail__", ("main",), 0),
            None,
            None,
            f"calls matched but {what} diverged — state capture is incomplete",
        )
    return report
