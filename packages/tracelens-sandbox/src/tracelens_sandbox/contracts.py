"""Replay contracts — shared vocabulary for S2.x. Spec: SPEC_5 §15–16 + A-R1.12/13/15.

These types encode the R1 decisions so implementers inherit them instead of
re-deriving them. Do not add fields casually: ledger keying is [DECISION R1].
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ReplayPolicy(StrEnum):
    """Per-boundary behavior when a call is dirty/overridden or diverges."""

    SERVE_RECORDED = "serve_recorded"  # default for divergence (A-R1)
    REEXECUTE_LIVE = "reexecute_live"  # PURE/READ opt-in; models under budget
    FAIL = "fail"  # default for COFR misses (SPEC_2 §7.6)
    PROMPT = "prompt"  # harness asks the human


class BoundaryPolicyClass(StrEnum):
    """A-R1.12: models are their own policy category."""

    MODEL = "model"  # re-execution permitted under max_cost_usd budget
    PURE_READ = "pure_read"  # re-executable on explicit opt-in
    WRITE_EXTERNAL = "write_external"  # NEVER live without --live <boundary_id>


@dataclass(frozen=True)
class LedgerKey:
    """[DECISION R1] Primary replay identity — observable at live call time.
    NEVER key by recorded span_id (unobservable in the re-execution)."""

    boundary_id: str
    actor_lineage: tuple[str, ...]  # root actor -> leaf actor ids
    invocation_index: int  # per (boundary, actor) ordinal


class DivergenceKind(StrEnum):
    """Shared replay divergence vocabulary.

    Harnessed verification currently emits the first four kinds below; the
    trace-only replay product persists the full set so DivergenceView has one
    contract rather than a sandbox/server mapping layer.
    """

    INPUT_MISMATCH = "input_mismatch"  # key hit, digest differs (code drift / nondeterminism)
    LEDGER_MISS = "ledger_miss"  # no entry (inserted call / COFR miss)
    BRANCH = "branch"  # router chose a path with no recorded subtree
    EXHAUSTED_STREAM = "exhausted_stream"  # clock/rng/uuid/input stream ran out
    BUDGET_EXCEEDED = "budget_exceeded"  # replay budget exhausted before a call/retry
    PROVIDER_ERROR = "provider_error"  # hosted model provider failed or timed out
    UNSUPPORTED_BOUNDARY = "unsupported_boundary"  # requested live/replay boundary unavailable
    COFR_MISS = "cofr_miss"  # memory key absent from copy-on-first-read snapshot


@dataclass
class Divergence:
    """First-class result object; rendered by the DivergenceView (SPEC_6 §21.6).
    A divergence is NEVER silently absorbed (SPEC_8 R1 countermeasure)."""

    kind: DivergenceKind
    key: LedgerKey
    recorded_input_digest: bytes | None
    actual_input_digest: bytes | None
    policy_applied: ReplayPolicy
    detail: str = ""
    realigned: bool = False  # anchor/LCS alignment engaged after this


@dataclass
class VerifyReport:
    """SPEC_5 §16.5 + A-R1.13: full digest chain, not just final output."""

    ok: bool
    boundary_calls_checked: int = 0
    first_divergence: Divergence | None = None
    final_output_digest_match: bool = False
    final_checkpoint_digest_match: bool = False
    write_digests_match: bool = False
    harness_error: str | None = None
    context: str = ""


# ESB layout constants — SPEC_5 §15. bundle members are addressed by these names;
# BundleReader/Writer and the freeze service must share them.
ESB_MANIFEST = "manifest.json"
ESB_EVENTS = "events.pb"
ESB_CHECKPOINT_DIR = "checkpoints/"
ESB_BLOB_DIR = "blobs/sha2/"
ESB_LEDGER = "ledger.idx"
ESB_ENV = "env.json"
ESB_VERSION = "1"
REDACTION_PROFILES = ("none", "standard", "strict")  # strict => manifest.matchable=false (A-R1.14)
DEFAULT_REPLAY_BUDGET_USD = 5.0
