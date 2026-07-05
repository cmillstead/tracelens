"""Verification mode — the soundness contract. Spec: SPEC_5 §16.5."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import Message
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import BundleReader
from tracelens_sandbox.contracts import VerifyReport
from tracelens_sandbox.harness import HarnessSpec, repo_root, run_harness
from tracelens_sandbox.ledger import ReplayLedger
from tracelens_sandbox.verifychain import Chain, ChainEntry, ChainTail, compare

SIDECAR_NAME = "verify.json"
DEFAULT_TIMEOUT_S = 10.0


def verify(
    bundle_path: str,
    entrypoint: str | None = None,
    *,
    cwd: str | Path | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    allow_network: bool = False,
) -> VerifyReport:
    """Run a harnessed verification of `bundle_path`.

    If `entrypoint` is omitted, examples/golden/verify.json sidecar metadata is
    used. Harness failures such as timeout or child crashes are reported as
    `harness_error`, never as replay divergences.
    """

    bundle = Path(bundle_path)
    sidecar_spec = _sidecar_spec(bundle) if entrypoint is None else {}
    resolved_entrypoint = entrypoint or sidecar_spec.get("entrypoint")
    if not resolved_entrypoint:
        return VerifyReport(ok=False, harness_error=f"no entrypoint for bundle {bundle}")

    resolved_cwd = _resolved_cwd(cwd, sidecar_spec)
    resolved_timeout = float(sidecar_spec.get("timeout_s", timeout_s))

    with BundleReader(bundle) as reader:
        recorded_events = _primary_trace_events(reader.read_events())
        recorded_ledger = ReplayLedger.from_bytes(reader.read_member(contracts.ESB_LEDGER))

    run = run_harness(
        HarnessSpec(
            entrypoint=resolved_entrypoint,
            cwd=resolved_cwd,
            timeout_s=resolved_timeout,
            allow_network=allow_network,
        )
    )
    context = _context_for(resolved_entrypoint, run.metadata)
    if run.harness_error:
        return VerifyReport(ok=False, harness_error=run.harness_error, context=context)

    live_events = _primary_trace_events(run.events)
    try:
        live_ledger = ReplayLedger.from_events(live_events)
    except ValueError as exc:
        return VerifyReport(ok=False, harness_error=str(exc), context=context)

    report = compare(
        _chain(recorded_ledger, recorded_events),
        _chain(live_ledger, live_events),
    )
    report.context = context
    return report


def summarize_report(report: VerifyReport) -> str:
    if report.ok:
        return (
            "verification ok: "
            f"{report.boundary_calls_checked} boundary call(s), "
            f"final_output={report.final_output_digest_match}, "
            f"final_checkpoint={report.final_checkpoint_digest_match}, "
            f"writes={report.write_digests_match}"
        )
    if report.harness_error:
        msg = f"harness error: {report.harness_error}"
        return f"{msg}\ncontext: {report.context}" if report.context else msg
    if report.first_divergence is None:
        return "verification failed: unknown divergence"
    div = report.first_divergence
    key = div.key
    lines = [
        "first divergence: "
        f"{div.kind} at {key.boundary_id} "
        f"actor={'/'.join(key.actor_lineage)} ordinal={key.invocation_index}",
        f"detail: {div.detail}",
    ]
    if div.recorded_input_digest is not None:
        lines.append(f"recorded: {div.recorded_input_digest.hex()}")
    if div.actual_input_digest is not None:
        lines.append(f"actual:   {div.actual_input_digest.hex()}")
    if report.context:
        lines.append(f"context: {report.context}")
    return "\n".join(lines)


def _chain(ledger: ReplayLedger, events: list[tlp_pb2.Event]) -> Chain:
    return Chain(
        entries=[
            ChainEntry(
                key=entry.key,
                input_digest=entry.input_digest,
                output_digest=entry.output_digest,
            )
            for entry in ledger.entries
        ],
        tail=_tail(events),
    )


def _primary_trace_events(events: list[tlp_pb2.Event]) -> list[tlp_pb2.Event]:
    trace_id = ""
    for event in events:
        if event.WhichOneof("body") == "workflow_start":
            trace_id = event.trace_id
            break
    if not trace_id and events:
        trace_id = events[0].trace_id
    return [event for event in events if event.trace_id == trace_id]


def _tail(events: list[tlp_pb2.Event]) -> ChainTail:
    return ChainTail(
        write_digests=tuple(_write_digests(events)),
        final_output_digest=_final_output_digest(events),
        final_checkpoint_digest=_final_checkpoint_digest(events),
    )


def _write_digests(events: list[tlp_pb2.Event]) -> list[bytes]:
    digests: list[bytes] = []
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case == "memory_op" and event.memory_op.op in (
            tlp_pb2.MemoryOp.WRITE,
            tlp_pb2.MemoryOp.DELETE,
        ):
            digests.append(_message_digest(event.memory_op.result))
        elif body_case == "state_change":
            digests.append(_value_or_message_digest(event.state_change.new))
        elif body_case == "cache_op" and event.cache_op.value.digest:
            digests.append(event.cache_op.value.digest)
    return digests


def _final_output_digest(events: list[tlp_pb2.Event]) -> bytes:
    for event in reversed(events):
        if event.WhichOneof("body") == "workflow_end":
            return _message_digest(event.workflow_end.result)
    return b""


def _final_checkpoint_digest(events: list[tlp_pb2.Event]) -> bytes:
    final_checkpoint_id = ""
    checkpoints: dict[str, bytes] = {}
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case == "workflow_end":
            final_checkpoint_id = event.workflow_end.final_checkpoint_id
        elif body_case == "checkpoint":
            checkpoints[event.checkpoint.checkpoint_id] = event.checkpoint.cas_digest
    return checkpoints.get(final_checkpoint_id, b"") if final_checkpoint_id else b""


def _value_or_message_digest(message: Message) -> bytes:
    if isinstance(message, tlp_pb2.Value) and message.digest:
        return message.digest
    return _message_digest(message)


def _message_digest(message: Message) -> bytes:
    return canonical.digest_json(MessageToDict(message, preserving_proto_field_name=True))


def _sidecar_spec(bundle: Path) -> dict[str, Any]:
    sidecar = bundle.parent / SIDECAR_NAME
    if not sidecar.is_file():
        return {}
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    bundles = data.get("bundles", {})
    return bundles.get(bundle.name, {})


def _resolved_cwd(cwd: str | Path | None, sidecar_spec: dict[str, Any]) -> Path:
    if cwd is not None:
        return _resolve_cwd(cwd, base=Path.cwd())
    if sidecar_spec:
        return _resolve_cwd(sidecar_spec.get("cwd", "."), base=repo_root())
    return Path.cwd().resolve()


def _resolve_cwd(cwd: str | Path, *, base: Path) -> Path:
    path = Path(cwd)
    if path.is_absolute():
        return path
    return (base / path).resolve()


def _context_for(entrypoint: str, metadata: dict) -> str:
    file = metadata.get("entrypoint_file") or entrypoint.split(":", 1)[0]
    line = int(metadata.get("entrypoint_line") or 0)
    if line:
        return f"{file}:{line} ({entrypoint})"
    return entrypoint
