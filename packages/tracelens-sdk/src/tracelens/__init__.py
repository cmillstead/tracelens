"""TraceLens SDK public API. Spec: SPEC_3 §9.1 (complete surface — implement THAT,
don't invent). Binding: SDK never crashes or blocks the host app (CLAUDE.md rule 12).

S1.3 part b implements: init, workflow/workflow_fn, step/step_fn, typed helpers,
raw emit, context/lifecycle accessors (current_trace_id/current_span_id/trace_url/
wrap_executor). `prompt()`, `state()`, `wrap_memory()`, `now()`/`random()`/`uuid4()`,
`checkpoint()`, `entrypoint()`, `instrument()`/`uninstrument()` remain S1.3 part c's
NotImplementedError stubs (record-mode primitives + adapters) — do not implement
them here.

Programmer-contract errors (documented per rule 6 below) are raised eagerly, from
the calling thread, when arguments are structurally invalid — e.g. calling
`workflow()`/`step()` outside a `with`/decorator use, or misusing a handle after
its block exited. Everything else (transport failures, oversized values, missing
init()) degrades to a warn-once no-op; it must never raise into the host app.
"""

from __future__ import annotations

import functools
import importlib
import logging
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any, TypeVar

from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens import audit, checkpoints, context, record, retro
from tracelens.client import Client
from tracelens.config import Config
from tracelens.config import resolve as resolve_config
from tracelens.events import make_event

__version__ = "0.1.0"


logger = logging.getLogger("tracelens")

_F = TypeVar("_F", bound=Callable[..., Any])

# ---------------------------------------------------------------------------
# Singleton state
# ---------------------------------------------------------------------------

_STATE_LOCK = threading.Lock()
_client: Client | None = None
_config: Config | None = None
_warned_uninitialized = False
_registered_boundary_lock = threading.Lock()
_registered_boundaries_by_trace: set[tuple[str, str]] = set()


def _warn_uninitialized_once(what: str) -> None:
    global _warned_uninitialized
    if _warned_uninitialized:
        return
    _warned_uninitialized = True
    logger.warning(
        "tracelens: %s called before tracelens.init() — no-op (call tracelens.init() first)",
        what,
    )


def _is_active() -> bool:
    """True iff init() has installed a real (non-no-op) client."""
    return _client is not None and _config is not None


def init(**config: object) -> None:
    """Spec: SPEC_3 §9.1 signature + §9.5 config resolution order.

    Idempotent: calling init() again resolves a fresh Config and Client,
    shutting down (flushing) the previous client first. `TRACELENS_DISABLED=1`
    (env or kwarg `disabled=True`) or `transport="none"` install a real Client
    wired to the `NoneTransport`, so every subsequent call is still safe and
    cheap, it just never ships events anywhere.
    """
    global _client, _config

    resolved = resolve_config(**config)
    if resolved.disabled:
        resolved = Config(**{**resolved.__dict__, "transport": "none"})
    new_client = Client(resolved)

    with _STATE_LOCK:
        old_client = _client
        # Reconfiguration must be exact: a second init() may turn patches on or
        # off, so restore old monkeypatches and install the new set while the
        # SDK singleton state is serialized.
        record.remove_patches()
        _clear_registered_boundaries()
        _client = new_client
        _config = resolved
        record.install_patches(resolved)

    if old_client is not None:
        old_client.shutdown()


def shutdown() -> None:
    """Flush and stop the background flusher thread. Safe to call when
    uninitialized (no-op)."""
    global _client, _config
    with _STATE_LOCK:
        # S1.3 part c: remove context-scoped patches BEFORE clearing
        # _client/_config (mirrors init()'s "install after state is set"
        # ordering).
        record.remove_patches()
        _clear_registered_boundaries()
        client = _client
        _client = None
        _config = None
    if client is not None:
        client.shutdown()


def flush(timeout_s: float = 5.0) -> bool:
    """Block the CALLING thread (never the host's hot emit path) until the
    queue drains or `timeout_s` elapses. Returns True if drained; False (and
    a warn-once) if uninitialized."""
    client = _client
    if client is None:
        _warn_uninitialized_once("tracelens.flush()")
        return False
    return client.flush(timeout_s=timeout_s)


# ---------------------------------------------------------------------------
# emit — the raw escape hatch every typed helper is built on
# ---------------------------------------------------------------------------


def emit(
    *,
    body: tuple[str, object] | None = None,
    determinism: str | int = "unspecified",
    effect: str | int = "unspecified",
    phase: str | int = "point",
    attributes: dict[str, object] | None = None,
    **body_kwargs: object,
) -> None:
    """Raw escape hatch (SPEC_3 §9.1 `tracelens.emit(body=..., determinism=...,
    effect=...)`). `body` is `(body_case, body_message)` — the oneof field
    name on `Event` and the already-constructed body message (see
    `tracelens.events.make_event`). No-op (warn-once) when uninitialized or
    body is missing/malformed; never raises into the host app."""
    if body is None:
        _warn_uninitialized_once("tracelens.emit() (missing body=)")
        return
    body_case, body_msg = body
    _emit_body(
        body_case,
        body_msg,
        determinism=determinism,
        effect=effect,
        phase=phase,
        attributes=attributes,
    )


def _emit_body(
    body_case: str,
    body_msg: object,
    *,
    determinism: str | int = "unspecified",
    effect: str | int = "unspecified",
    phase: str | int = "point",
    attributes: dict[str, object] | None = None,
    span_id: str | None = None,
    parent_span_id: str | None = None,
    trace_id: str | None = None,
    session_id: str | None = None,
) -> tlp_pb2.Event | None:
    """Shared plumbing: build the envelope via `make_event` and hand the
    finished Event to the client's non-blocking `emit()`. Returns the built
    event (useful to callers that need its event_id, e.g. for provenance)
    or None if uninitialized/failed — this function NEVER raises into the
    host app (CLAUDE.md rule 12); construction errors are caught and warned."""
    client = _client
    cfg = _config
    if client is None or cfg is None:
        _warn_uninitialized_once("tracelens event emission")
        return None
    try:
        event = make_event(
            body_case,
            body_msg,
            config=cfg,
            phase=phase,
            determinism=determinism,
            effect=effect,
            attributes=attributes,
            span_id=span_id,
            parent_span_id=parent_span_id,
            trace_id=trace_id,
            session_id=session_id,
        )
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        _warn_once_generic("event construction failed; event dropped")
        return None

    # S1.3 part c provenance indexing (SPEC_2 §7.4): record.py cannot know its
    # own event_id/field_path at Value-build time, so we index `call.input`
    # and `result.output` here, right after make_event() mints the event_id.
    # See record.py's module docstring for the full mechanism; this call
    # never raises.
    record._on_event_built(event)

    # S1.3 part c retroactive record (SPEC_3 §9.4), fixed per C2 (A-R2.1's
    # sibling critical finding, A-R2 review): while a trace is buffering
    # (config.mode == "observe" with record_triggers active), route EVERY
    # event -- including workflow_start/workflow_end -- into the in-memory
    # retro buffer instead of the live Client queue. Nothing ships live at
    # construction time for a buffering trace; `workflow()`'s finally block
    # decides at flush time whether the whole buffer (lifecycle events
    # included) ships as RECORD, or only the lifecycle events re-ship at
    # OBSERVE (see retro.py's module docstring for the full design).
    if event.trace_id and retro.is_buffering(event.trace_id):
        retro.buffer_event(event.trace_id, event)
        return event

    client.emit(event)
    return event


_warn_once_lock = threading.Lock()
_warned_messages: set[str] = set()


def _warn_once_generic(message: str) -> None:
    with _warn_once_lock:
        if message in _warned_messages:
            return
        _warned_messages.add(message)
    logger.warning("tracelens: %s", message, exc_info=True)


def _warn_once_plain(message: str) -> None:
    with _warn_once_lock:
        if message in _warned_messages:
            return
        _warned_messages.add(message)
    logger.warning("tracelens: %s", message)


# ---------------------------------------------------------------------------
# Value construction helper (sync wrapper over the async CAS-aware builder)
# ---------------------------------------------------------------------------

_VALID_REDACTION_PROFILES = {"none", "standard", "strict"}


def _redaction_profile() -> str:
    cfg = _config
    raw = None if cfg is None else cfg.redact
    if raw is None:
        return "none"
    if isinstance(raw, str) and raw in _VALID_REDACTION_PROFILES:
        return raw
    _warn_once_plain(
        "invalid Config.redact value; value capture degraded to digest-only "
        "(expected None, 'none', 'standard', or 'strict')"
    )
    return "__invalid__"


def _bounded_repr(payload: object, *, limit: int = 512) -> str:
    try:
        text = repr(payload)
    except Exception:  # noqa: BLE001 - repr() itself can be hostile
        return "<repr failed>"
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _unserializable_payload(payload: object, *, include_repr: bool) -> dict[str, object]:
    typ = type(payload)
    out: dict[str, object] = {
        "__tracelens_capture_incomplete__": True,
        "type": f"{typ.__module__}.{typ.__qualname__}",
    }
    if include_repr:
        out["repr"] = _bounded_repr(payload)
    return out


def _value_from_json_metadata(
    metadata: object,
    *,
    inline: bool,
    capture_incomplete: bool,
    detector: str | None = None,
) -> tlp_pb2.Value:
    content = canonical.canonicalize(metadata)
    value = tlp_pb2.Value(
        media_type="application/json",
        digest=canonical.digest(content),
        size_bytes=len(content),
        capture_incomplete=capture_incomplete,
    )
    if inline:
        value.inline = content
    if detector:
        value.redactions.append(tlp_pb2.Redaction(json_path="$", detector=detector))
    return value


def _digest_only_or_incomplete(
    payload: object,
    *,
    detector: str,
    capture_incomplete_on_failure: bool,
) -> tlp_pb2.Value:
    try:
        content = canonical.canonicalize(payload)
    except Exception:  # noqa: BLE001 - unsupported values must never escape
        return _value_from_json_metadata(
            _unserializable_payload(payload, include_repr=False),
            inline=False,
            capture_incomplete=capture_incomplete_on_failure,
            detector=detector,
        )
    value = tlp_pb2.Value(
        media_type="application/json",
        digest=canonical.digest(content),
        size_bytes=len(content),
    )
    value.redactions.append(tlp_pb2.Redaction(json_path="$", detector=detector))
    return value


def _build_value_sync(payload: object, *, capture_content: bool) -> tlp_pb2.Value:
    """Build a `tlp.v2.Value` for `payload` as JSON, honoring `capture_content`.

    When `capture_content` is False (SPEC_3 §9.1 `capture_content=False`), the
    value is digest+len only: `capture_incomplete` stays False (this isn't a
    size-cap situation, it's a deliberate redaction), but no inline/blob
    content is attached — accomplished by canonicalizing to compute digest+size
    and then representing an EMPTY inline payload's digest instead so nothing
    of the actual content ever reaches the wire. A `redactions` entry marks
    the hole as deliberate per SPEC_2 §7.3 ("Redaction holes are recorded so
    replay knows they're deliberate").

    `tracelens_core.values.build_value` is async (it may need to await a CAS
    upload); the SDK's public surface is sync-first (SPEC_3 §9 "the SDK must
    never crash or block the host app" refers to queue/transport I/O, not this
    in-process canonicalization). No CAS store is wired into the SDK Client in
    S1.3 (S1.4 lands the server/store side), so this always uses
    `tracelens_core.values.build_value_sync`, the pure-CPU, no-store, no-event-
    loop counterpart to `build_value(..., store=None)` — values are
    inline-if-small, else `capture_incomplete` (never truncated, per CLAUDE.md
    rule 6). Unlike `asyncio.run(build_value(...))`, calling a plain sync
    function never raises when the calling thread already has a running event
    loop (async host apps), which is exactly the crash this helper must avoid
    (CLAUDE.md rule 12).
    """
    from tracelens_core.values import build_value_sync

    if not capture_content:
        return _digest_only_or_incomplete(
            payload,
            detector="capture_content=false",
            capture_incomplete_on_failure=True,
        )

    profile = _redaction_profile()
    if profile == "__invalid__":
        return _digest_only_or_incomplete(
            payload,
            detector="invalid-redaction-profile",
            capture_incomplete_on_failure=True,
        )

    try:
        if profile == "none":
            value = build_value_sync(payload, "application/json")
        else:
            from tracelens_core.redaction import apply_profile

            original = canonical.canonicalize(payload)
            redacted_payload, redactions = apply_profile(payload, profile)
            value = build_value_sync(redacted_payload, "application/json")
            # SPEC_2 A-R1.8: digest/size are over pre-redaction canonical
            # bytes, while inline/blob content may be redacted.
            value.digest = canonical.digest(original)
            value.size_bytes = len(original)
            for item in redactions:
                value.redactions.append(
                    tlp_pb2.Redaction(
                        json_path=str(item.get("json_path", "$")),
                        detector=str(item.get("detector", profile)),
                    )
                )
    except Exception:  # noqa: BLE001 - SDK capture must never crash host code
        _warn_once_generic("value capture failed; emitting capture_incomplete placeholder")
        value = _value_from_json_metadata(
            _unserializable_payload(payload, include_repr=(profile == "none")),
            inline=(profile == "none"),
            capture_incomplete=True,
            detector=None if profile == "none" else f"redact:{profile}",
        )

    # S1.3 part c provenance (SPEC_2 §7.4): a TrackedStr (returned by
    # `tracelens.prompt(...)`) carries pre-computed DataRefs pointing at the
    # events that captured its template variables' values. This check is
    # deliberately TOP-LEVEL only — a TrackedStr nested inside a dict/list
    # payload (e.g. `step(input={"a": prompt_result})`) is NOT detected; see
    # `record.py`'s module docstring for the full mechanism and this known
    # limitation. Done AFTER computing digest/inline/blob so the Value's own
    # identity (a TrackedStr IS-A str, canonicalizes identically) is
    # unaffected by carrying provenance.
    if isinstance(payload, record.TrackedStr):
        value.derived_from.extend(payload.derived_from)

    return value


_DETERMINISM_ENUMS = {
    "deterministic": tlp_pb2.DETERMINISTIC,
    "seeded": tlp_pb2.SEEDED,
    "nondeterministic": tlp_pb2.NONDETERMINISTIC,
    "unspecified": tlp_pb2.DETERMINISM_UNSPECIFIED,
}
_EFFECT_ENUMS = {
    "pure": tlp_pb2.PURE,
    "read": tlp_pb2.READ,
    "write": tlp_pb2.WRITE,
    "external": tlp_pb2.EXTERNAL,
    "unspecified": tlp_pb2.EFFECT_UNSPECIFIED,
}


def _emit_register_boundary_once(
    boundary_id: str,
    *,
    determinism: str,
    effect: str,
    schema_hash: bytes = b"",
    source: str = "dynamic",
    registry_complete: bool = False,
) -> None:
    """Emit a per-trace RegisterBoundary declaration for SDK-built boundaries."""
    trace_id = context.get_context().trace_id
    if not trace_id:
        return
    determinism_enum, determinism_name = _boundary_determinism(determinism)
    effect_enum, effect_name = _boundary_effect(effect)
    key = (trace_id, boundary_id)
    with _registered_boundary_lock:
        if key in _registered_boundaries_by_trace:
            return
        _registered_boundaries_by_trace.add(key)
    _emit_body(
        "register_boundary",
        tlp_pb2.RegisterBoundary(
            boundary_id=boundary_id,
            determinism=determinism_enum,
            effect=effect_enum,
            schema_hash=schema_hash,
            source=source,
            registry_complete=registry_complete,
        ),
        phase="point",
        determinism=determinism_name,
        effect=effect_name,
    )


def _boundary_determinism(value: str) -> tuple[int, str]:
    enum = _DETERMINISM_ENUMS.get(value)
    if enum is None:
        _warn_once_plain(f"unknown determinism value {value!r}; using 'unspecified'")
        return tlp_pb2.DETERMINISM_UNSPECIFIED, "unspecified"
    return enum, value


def _boundary_effect(value: str) -> tuple[int, str]:
    enum = _EFFECT_ENUMS.get(value)
    if enum is None:
        _warn_once_plain(f"unknown effect value {value!r}; using 'unspecified'")
        return tlp_pb2.EFFECT_UNSPECIFIED, "unspecified"
    return enum, value


def _clear_registered_boundaries(trace_id: str | None = None) -> None:
    with _registered_boundary_lock:
        if trace_id is None:
            _registered_boundaries_by_trace.clear()
            return
        stale = {key for key in _registered_boundaries_by_trace if key[0] == trace_id}
        _registered_boundaries_by_trace.difference_update(stale)


# ---------------------------------------------------------------------------
# workflow() context manager / workflow_fn() decorator
# ---------------------------------------------------------------------------


class WorkflowHandle:
    """Returned by `with tracelens.workflow(...) as wf:`. Exposes `trace_id`,
    `set_output(x)`, `fail(err)`, and `metric(**kv)`. Methods are safe no-ops
    when the SDK is uninitialized."""

    def __init__(self, trace_id: str | None) -> None:
        self.trace_id = trace_id
        self._output: object = None
        self._output_set = False
        self._error: BaseException | None = None
        self._metrics: dict[str, object] = {}

    def set_output(self, output: object) -> None:
        """Record the workflow's final output; used to build `WorkflowEnd`
        on context-manager exit. Calling this multiple times keeps the last
        value (last-write-wins), matching typical handler usage."""
        self._output = output
        self._output_set = True

    def fail(self, err: BaseException | str) -> None:
        """Explicitly mark the workflow as failed with `err`, independent of
        whether an exception actually propagates out of the `with` block
        (e.g. a caught-and-handled error the developer still wants recorded
        as a workflow failure)."""
        self._error = err if isinstance(err, BaseException) else RuntimeError(str(err))

    def metric(self, **kv: object) -> None:
        """Attach ad-hoc metrics to the workflow; merged into WorkflowEnd's
        attributes at emit time."""
        self._metrics.update(kv)


@contextmanager
def workflow(
    name: str,
    *,
    input: object = None,  # noqa: A002 - matches SPEC_3 §9.1 kwarg name exactly
    tags: Sequence[str] | None = None,
    session_id: str | None = None,
) -> Iterator[WorkflowHandle]:
    """`with tracelens.workflow(name, input=..., tags=..., session_id=...) as wf:`
    (SPEC_3 §9.1). Programmer-contract validation (`name` must be a non-empty
    str) raises eagerly and synchronously — everything past that point is a
    safe no-op when uninitialized. User exceptions from inside the `with`
    block are ALWAYS re-raised (CLAUDE.md rule 12: that rule protects the host
    from OUR bugs, not from the user's own workflow code)."""
    if not isinstance(name, str) or not name:
        raise ValueError("tracelens.workflow(name=...) requires a non-empty str name")

    boundary_id = f"workflow:{name}"
    trace_ctx = context.new_trace()
    ctx_token = context.set_context(trace_ctx)
    span_token = context.push_span()
    handle = WorkflowHandle(trace_id=trace_ctx.trace_id)

    cfg = _config
    capture_content = cfg.capture_content if cfg is not None else True

    # S1.3 part c retroactive record (SPEC_3 §9.4): register this trace as
    # buffering BEFORE any events emit, only if the ambient config calls for
    # it (mode="observe" + record_triggers). `_emit_body` checks
    # `retro.is_buffering(trace_id)` on every call after this point.
    trace_id = trace_ctx.trace_id
    retro_buffering = cfg is not None and retro.should_buffer(cfg) and trace_id is not None
    if retro_buffering:
        retro.start_trace(trace_id, cfg)  # type: ignore[arg-type]

    checkpoint_id = ""
    if _is_active():
        try:
            checkpoint_msg = checkpoints.build_start_checkpoint()
            checkpoint_id = checkpoint_msg.checkpoint_id
            _emit_start_checkpoint(checkpoint_msg)
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            _warn_once_generic("WORKFLOW_START checkpoint assembly failed")

    _emit_register_boundary_once(
        boundary_id,
        determinism="nondeterministic",
        effect="external",
        source="dynamic",
    )
    input_value = _build_value_sync(input, capture_content=capture_content)
    _emit_body(
        "workflow_start",
        tlp_pb2.WorkflowStart(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=context.next_invocation_index(
                    boundary_id, trace_ctx.trace_id, trace_ctx.actor_id
                ),
                input=input_value,
            ),
            workflow_name=name,
            tags=list(tags) if tags else [],
            env=cfg.env if cfg is not None else "",
            start_checkpoint_id=checkpoint_id,
        ),
        phase="start",
        determinism="nondeterministic",
        effect="external",
        session_id=session_id,
    )

    status = "success"
    error_detail: tlp_pb2.ErrorDetail | None = None
    try:
        yield handle
    except BaseException as exc:
        status = "failure"
        error_detail = _error_detail_from_exception(exc)
        handle._error = exc
        raise
    finally:
        if handle._error is not None and error_detail is None:
            status = "failure"
            error_detail = _error_detail_from_exception(handle._error)
        output_value = (
            _build_value_sync(handle._output, capture_content=capture_content)
            if handle._output_set
            else _build_value_sync(None, capture_content=capture_content)
        )
        result = tlp_pb2.BoundaryResult(
            output=output_value,
            status=tlp_pb2.SUCCESS if status == "success" else tlp_pb2.ERROR,
        )
        if error_detail is not None:
            result.error.CopyFrom(error_detail)

        # S1.3 part c retroactive record (SPEC_3 §9.4), C2 fix: workflow_end
        # is emitted via `_emit_body` FIRST, same as every other event -- if
        # the trace is still buffering, `_emit_body` routes it into the
        # buffer instead of shipping it live (no more special-casing). ONLY
        # after workflow_end has joined the buffer do we decide whether to
        # flush the whole thing as RECORD or discard it (re-shipping just the
        # lifecycle bookends at OBSERVE) -- this guarantees workflow_end is
        # ALWAYS part of whichever fate the rest of the trace gets, so a
        # triggered flush never leaves it stranded at OBSERVE (the bug C2
        # fixes) and a discard still gets a summary event pair emitted below.
        _emit_body(
            "workflow_end",
            tlp_pb2.WorkflowEnd(result=result),
            phase="end",
            determinism="nondeterministic",
            effect="external",
            attributes=dict(handle._metrics) if handle._metrics else None,
            session_id=session_id,
        )

        if retro_buffering and trace_id is not None:
            should_flush = retro.end_trace(trace_id, failed=(status == "failure"), config=cfg)
            buffered_events = retro.take_buffered(trace_id)
            if should_flush:
                # Every buffered event -- including workflow_start and
                # workflow_end -- was built while ambient config.mode was
                # "observe" (hence currently tagged OBSERVE); fix all of them
                # up to RECORD before shipping, in buffer order (which
                # already preserves workflow_start-first / workflow_end-last,
                # since that's construction order). Nothing from a triggered
                # trace ships as OBSERVE.
                client = _client
                for buffered_event in buffered_events:
                    buffered_event.capture_mode = tlp_pb2.RECORD
                    if client is not None:
                        client.emit(buffered_event)
            else:
                # No trigger: everything buffered is discarded EXCEPT the
                # workflow_start/workflow_end lifecycle bookends, which
                # re-ship at their original OBSERVE fidelity -- this is what
                # gives an untriggered observe+trigger trace at least a
                # summary in the UI, matching the pre-C2-fix behavior for the
                # no-trigger path (see test_success_with_no_trigger_discards_
                # buffered_events).
                client = _client
                if client is not None:
                    for lifecycle_event in retro.filter_lifecycle_only(buffered_events):
                        client.emit(lifecycle_event)

        _clear_registered_boundaries(trace_id)
        context.pop_span(span_token)
        context.reset_context(ctx_token)


def _emit_start_checkpoint(checkpoint_msg: tlp_pb2.Checkpoint) -> None:
    """Emit the WORKFLOW_START checkpoint as its own `checkpoint` (CheckpointRef)
    event. No CAS store is wired into the SDK in S1.3 (deviation, documented in
    the report): `cas_digest` is the sha256 of the checkpoint's canonical JSON
    representation regardless of whether a store exists to dereference it by
    digest later, and the full checkpoint content rides along inline as a
    `checkpoint_json` attribute when it fits the 4096-char attribute-string cap
    (CLAUDE.md rule 6: never truncate — if it doesn't fit inline and no store
    is configured, the digest/id are still emitted so the checkpoint is at
    least addressable, and this is flagged via `capture_incomplete=true`)."""
    checkpoint_dict = MessageToDict(checkpoint_msg, preserving_proto_field_name=True)
    canonical_bytes = canonical.canonicalize(checkpoint_dict)
    digest = canonical.digest(canonical_bytes)

    attributes: dict[str, object] = {}
    checkpoint_json = canonical_bytes.decode("utf-8")
    if len(checkpoint_json) <= 4096:
        attributes["checkpoint_json"] = checkpoint_json
    else:
        attributes["capture_incomplete"] = True

    _emit_body(
        "checkpoint",
        tlp_pb2.CheckpointRef(
            checkpoint_id=checkpoint_msg.checkpoint_id,
            kind=checkpoint_msg.kind,
            cas_digest=digest,
        ),
        phase="point",
        attributes=attributes,
    )


def _error_detail_from_exception(exc: BaseException) -> tlp_pb2.ErrorDetail:
    import traceback

    stacktrace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return tlp_pb2.ErrorDetail(
        type=type(exc).__name__,
        message=str(exc),
        stacktrace=stacktrace[:65536],  # SPEC_2 §7.2 error.stacktrace <=64 KiB
        handled=False,
    )


def workflow_fn(name: str) -> Callable[[_F], _F]:
    """`@tracelens.workflow_fn("support-triage")` decorator form of `workflow()`
    (SPEC_3 §9.1). The wrapped function's first positional/keyword argument
    convention is left to the caller; the decorator passes no `input=` unless
    the wrapped call site does — instead, `input` defaults to a best-effort
    canonical snapshot of the call's `args`/`kwargs`."""

    def decorator(fn: _F) -> _F:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> object:
            call_input = {
                "args": [_safe_repr(a) for a in args],
                "kwargs": {k: _safe_repr(v) for k, v in kwargs.items()},
            }
            with workflow(name, input=call_input) as wf:
                result = fn(*args, **kwargs)
                wf.set_output(_safe_repr(result))
                return result

        return wrapper  # type: ignore[return-value]

    return decorator


def _safe_repr(value: object) -> object:
    """Best-effort JSON-safe snapshot of an arbitrary Python value for
    auto-derived workflow/step `input`/`output` in decorator form. Falls back
    to `repr()` for anything `tracelens_core.canonical` can't serialize as
    JSON, rather than raising (CLAUDE.md rule 12 spirit: capture must never
    crash the host)."""
    try:
        canonical.canonicalize(value)
    except Exception:  # noqa: BLE001
        return repr(value)
    return value


# ---------------------------------------------------------------------------
# step() context manager / step_fn() decorator
# ---------------------------------------------------------------------------


class StepHandle:
    """Returned by `with tracelens.step(...) as s:`. Exposes `set_output(x)`
    and `metric(**kv)`."""

    def __init__(self) -> None:
        self._output: object = None
        self._output_set = False
        self._metrics: dict[str, object] = {}

    def set_output(self, output: object) -> None:
        self._output = output
        self._output_set = True

    def metric(self, **kv: object) -> None:
        self._metrics.update(kv)


@contextmanager
def step(
    name: str,
    *,
    input: object = None,  # noqa: A002 - matches SPEC_3 §9.1 kwarg name exactly
    determinism: str | None = None,
    effect: str | None = None,
) -> Iterator[StepHandle]:
    """`with tracelens.step(name, input=..., determinism=..., effect=...) as s:`
    (SPEC_3 §9.1). Default determinism/effect per SPEC_2 §7.2's `step` row:
    "user-declared, default NONDET/EXTERNAL" — i.e. when the caller doesn't
    pass them, the fail-safe worst case applies (CLAUDE.md rule 5). User
    exceptions are ALWAYS re-raised."""
    if not isinstance(name, str) or not name:
        raise ValueError("tracelens.step(name=...) requires a non-empty str name")

    boundary_id = f"step:{name}"
    span_token = context.push_span()
    handle = StepHandle()

    # S1.3 part c socket audit (SPEC_3 §9.3): mark this span's body as an
    # "attributable instrumented boundary" so any socket.connect() inside it
    # is not flagged as uninstrumented. `step()` is the one call site the
    # milestone names explicitly; individual typed helpers don't do real I/O
    # in this codebase yet (adapters land in S1.6), so they aren't wired here.
    audit.boundary_enter()

    cfg = _config
    capture_content = cfg.capture_content if cfg is not None else True
    step_ctx = context.get_context()
    trace_id = step_ctx.trace_id

    resolved_determinism = determinism if determinism is not None else "nondeterministic"
    resolved_effect = effect if effect is not None else "external"
    _, resolved_determinism = _boundary_determinism(resolved_determinism)
    _, resolved_effect = _boundary_effect(resolved_effect)

    _emit_register_boundary_once(
        boundary_id,
        determinism=resolved_determinism,
        effect=resolved_effect,
        source="dynamic",
    )
    input_value = _build_value_sync(input, capture_content=capture_content)
    _emit_body(
        "step_start",
        tlp_pb2.StepStart(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=context.next_invocation_index(
                    boundary_id, trace_id, step_ctx.actor_id
                ),
                input=input_value,
            )
        ),
        phase="start",
        determinism=resolved_determinism,
        effect=resolved_effect,
    )

    start_time = _perf_counter()
    status = "success"
    error_detail: tlp_pb2.ErrorDetail | None = None
    try:
        yield handle
    except BaseException as exc:
        status = "failure"
        error_detail = _error_detail_from_exception(exc)
        raise
    finally:
        duration_ms = (_perf_counter() - start_time) * 1000.0
        output_value = (
            _build_value_sync(handle._output, capture_content=capture_content)
            if handle._output_set
            else _build_value_sync(None, capture_content=capture_content)
        )
        metrics = tlp_pb2.Metrics(duration_ms=duration_ms)
        result = tlp_pb2.BoundaryResult(
            output=output_value,
            status=tlp_pb2.SUCCESS if status == "success" else tlp_pb2.ERROR,
            metrics=metrics,
        )
        if error_detail is not None:
            result.error.CopyFrom(error_detail)
        _emit_body(
            "step_end",
            tlp_pb2.StepEnd(result=result),
            phase="end",
            determinism=resolved_determinism,
            effect=resolved_effect,
            attributes=dict(handle._metrics) if handle._metrics else None,
        )
        audit.boundary_exit()
        context.pop_span(span_token)


def _perf_counter() -> float:
    import time

    return time.perf_counter()


def step_fn(name: str) -> Callable[[_F], _F]:
    """`@tracelens.step_fn("rerank")` decorator form of `step()` (SPEC_3 §9.1)."""

    def decorator(fn: _F) -> _F:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> object:
            call_input = {
                "args": [_safe_repr(a) for a in args],
                "kwargs": {k: _safe_repr(v) for k, v in kwargs.items()},
            }
            with step(name, input=call_input) as s:
                result = fn(*args, **kwargs)
                s.set_output(_safe_repr(result))
                return result

        return wrapper  # type: ignore[return-value]

    return decorator


# ---------------------------------------------------------------------------
# Typed helpers (SPEC_3 §9.1) — each emits the correctly-classed boundary
# event per SPEC_2 §7.2, with the row's default determinism/effect.
# ---------------------------------------------------------------------------


def _next_index(boundary_id: str) -> int:
    """Per-actor invocation index for `boundary_id` (SPEC_2 §7.2 [DECISION
    R1]). trace_id and actor_id are both taken from the CURRENT execution
    context at call time -- never hardcoded -- so two actors emitting the
    same boundary_id concurrently within one trace each get their own
    0,1,2,... sequence (CLAUDE.md rule 3 / C2 fix)."""
    ctx = context.get_context()
    return context.next_invocation_index(boundary_id, ctx.trace_id, ctx.actor_id)


def _capture_content() -> bool:
    cfg = _config
    return cfg.capture_content if cfg is not None else True


def router_decision(
    *,
    router_name: str,
    input: object = None,  # noqa: A002
    chosen: str,
    alternatives: Sequence[Mapping[str, object]] | None = None,
    chosen_score: float = 0.0,
    threshold: float = 0.0,
    strategy: str = "rule",
    reason: str = "",
) -> None:
    """SPEC_2 §7.2 `router` row: strategy-dependent determinism/effect — since
    the SDK cannot infer the router's own implementation, this typed helper
    uses the fail-safe UNSPECIFIED default (CLAUDE.md rule 5) unless the
    caller's `strategy` clearly implies determinism (`"rule"` -> DETERMINISTIC/
    PURE); anything else stays UNSPECIFIED/UNSPECIFIED."""
    boundary_id = f"router:{router_name}"
    determinism, effect = (
        ("deterministic", "pure")
        if strategy == "rule"
        else (
            "unspecified",
            "unspecified",
        )
    )
    alts = [
        tlp_pb2.Alternative(option=str(a.get("option", "")), score=float(a.get("score", 0.0)))
        for a in (alternatives or [])
    ]
    if determinism != "unspecified" and effect != "unspecified":
        _emit_register_boundary_once(
            boundary_id,
            determinism=determinism,
            effect=effect,
            source="dynamic",
        )
    _emit_body(
        "router",
        tlp_pb2.RouterDecision(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_build_value_sync(input, capture_content=_capture_content()),
            ),
            router_name=router_name,
            strategy=strategy,
            chosen=chosen,
            chosen_score=chosen_score,
            alternatives=alts,
            threshold=threshold,
            reason=reason,
        ),
        determinism=determinism,
        effect=effect,
    )


def validation(
    *,
    validator: str,
    passed: bool,
    failures: Sequence[Mapping[str, object]] | None = None,
    target: object = None,
    action_taken: str = "pass_through",
    validator_version: str = "",
    attempt: int = 1,
) -> None:
    """SPEC_2 §7.2 `validation` row: default DETERMINISTIC / PURE. `target` is
    `span_or_id` per SPEC_3 §9.1 — a span_id string, or an object exposing
    `.span_id`/`.trace_id` (e.g. a `WorkflowHandle`/`StepHandle` isn't such an
    object today, so plain strings are the primary supported form; anything
    else is coerced via `str()`)."""
    boundary_id = f"validation:{validator}"
    if isinstance(target, str):
        target_span_id = target
    else:
        target_span_id = str(target) if target is not None else ""
    fails = [
        tlp_pb2.ValidationFailure(
            path=str(f.get("path", "")),
            rule=str(f.get("rule", "")),
            message=str(f.get("message", "")),
        )
        for f in (failures or [])
    ]
    _emit_register_boundary_once(
        boundary_id,
        determinism="deterministic",
        effect="pure",
        source="dynamic",
    )
    _emit_body(
        "validation",
        tlp_pb2.Validation(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_build_value_sync(target, capture_content=_capture_content()),
            ),
            validator=validator,
            validator_version=validator_version,
            target_span_id=target_span_id,
            passed=passed,
            failures=fails,
            attempt=attempt,
            action_taken=action_taken,
        ),
        determinism="deterministic",
        effect="pure",
    )


def memory_read(store: str, key: str, value: object = None, *, hit: bool = True) -> None:
    """SPEC_2 §7.2 `memory` row: default READ effect; determinism UNSPECIFIED
    (a memory store's determinism depends on the backend, which the SDK
    cannot infer generically)."""
    _memory_op(store, [key], op="read", value=value, hit=hit, effect="read")


def memory_write(store: str, key: str, value: object = None) -> None:
    _memory_op(store, [key], op="write", value=value, hit=True, effect="write")


def _memory_op(
    store: str,
    keys: Sequence[str],
    *,
    op: str,
    value: object,
    hit: bool,
    effect: str,
) -> None:
    boundary_id = f"memory:{store}"
    op_enum = {
        "read": tlp_pb2.MemoryOp.READ,
        "write": tlp_pb2.MemoryOp.WRITE,
        "delete": tlp_pb2.MemoryOp.DELETE,
        "scan": tlp_pb2.MemoryOp.SCAN,
    }[op]
    determinism = "nondeterministic"
    _emit_register_boundary_once(
        boundary_id,
        determinism=determinism,
        effect=effect,
        source="dynamic",
    )
    output_value = _build_value_sync(value, capture_content=_capture_content())
    _emit_body(
        "memory_op",
        tlp_pb2.MemoryOp(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_build_value_sync(list(keys), capture_content=_capture_content()),
            ),
            op=op_enum,
            keys=list(keys),
            result=tlp_pb2.BoundaryResult(output=output_value, status=tlp_pb2.SUCCESS),
            hit=hit,
        ),
        determinism=determinism,
        effect=effect,
    )


def cache_hit(name: str, key: str, *, saved_cost_usd: float = 0.0, saved_ms: float = 0.0) -> None:
    """SPEC_2 §7.2 `cache` row: default DETERMINISTIC / READ."""
    _cache_op(name, key, hit=True, saved_cost_usd=saved_cost_usd, saved_ms=saved_ms)


def cache_miss(name: str, key: str) -> None:
    _cache_op(name, key, hit=False, saved_cost_usd=0.0, saved_ms=0.0)


def _cache_op(name: str, key: str, *, hit: bool, saved_cost_usd: float, saved_ms: float) -> None:
    boundary_id = f"cache:{name}"
    _emit_register_boundary_once(
        boundary_id,
        determinism="deterministic",
        effect="read",
        source="dynamic",
    )
    _emit_body(
        "cache_op",
        tlp_pb2.CacheOp(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_build_value_sync(key, capture_content=_capture_content()),
            ),
            hit=hit,
            namespace=name,
            saved_cost_usd=saved_cost_usd,
            saved_ms=saved_ms,
        ),
        determinism="deterministic",
        effect="read",
    )


def state_changed(scope: str, path: str, old: object, new: object) -> None:
    """SPEC_2 §7.2 `state` row: default DETERMINISTIC / WRITE."""
    boundary_id = f"state:{scope}"
    capture_content = _capture_content()
    _emit_register_boundary_once(
        boundary_id,
        determinism="deterministic",
        effect="write",
        source="dynamic",
    )
    _emit_body(
        "state_change",
        tlp_pb2.StateChange(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
                input=_build_value_sync(path, capture_content=capture_content),
            ),
            scope=scope,
            path=path,
            old=_build_value_sync(old, capture_content=capture_content),
            new=_build_value_sync(new, capture_content=capture_content),
        ),
        determinism="deterministic",
        effect="write",
    )


def external_input(
    *, kind: str, payload: object = None, source: str = "", comment: str = ""
) -> None:
    """SPEC_2 §7.2 `input` row: default NONDETERMINISTIC / EXTERNAL."""
    boundary_id = f"input:{kind}"
    _emit_register_boundary_once(
        boundary_id,
        determinism="nondeterministic",
        effect="external",
        source="dynamic",
    )
    _emit_body(
        "input",
        tlp_pb2.ExternalInput(
            call=tlp_pb2.BoundaryCall(
                boundary_id=boundary_id,
                invocation_index=_next_index(boundary_id),
            ),
            payload=_build_value_sync(payload, capture_content=_capture_content()),
            source=source,
            comment=comment,
        ),
        determinism="nondeterministic",
        effect="external",
    )


def log(level: str, message: str, *, data: Mapping[str, object] | None = None) -> None:
    """SPEC_2 §7.2 `log` row: POINT event, no determinism/effect classing
    (both stay UNSPECIFIED — logs aren't boundary calls)."""
    _emit_body(
        "log",
        tlp_pb2.Log(
            level=level,
            message=message,
            data=_build_value_sync(dict(data) if data else {}, capture_content=_capture_content()),
        ),
        phase="point",
    )


# ---------------------------------------------------------------------------
# Context & lifecycle accessors
# ---------------------------------------------------------------------------


def current_trace_id() -> str | None:
    return context.get_context().trace_id


def current_span_id() -> str | None:
    return context.get_context().current_span_id


def trace_url() -> str | None:
    """`{endpoint}/p/{project}/traces/{trace_id}` (SPEC_3 §9.1). Returns None
    (warn-once) when uninitialized or no trace is active."""
    cfg = _config
    if cfg is None:
        _warn_uninitialized_once("tracelens.trace_url()")
        return None
    trace_id = current_trace_id()
    if trace_id is None:
        return None
    return f"{cfg.endpoint.rstrip('/')}/p/{cfg.project}/traces/{trace_id}"


def wrap_executor(ex: Any) -> Any:
    """Wrap a `concurrent.futures.Executor`-like object so `submit`/`map`
    propagate the current `ExecutionContext` into worker threads via
    `context.copy_context()` (SPEC_3 §9.1). Returns a thin proxy; safe to call
    even when uninitialized (context propagation works regardless of whether
    a Client is installed)."""
    return _ExecutorContextProxy(ex)


class _ExecutorContextProxy:
    """Proxies `submit`/`map`/`shutdown`/context-manager protocol to the
    wrapped executor, running the callable inside a snapshot of the caller's
    contextvars Context (trace/span/actor) so worker threads see the same
    trace the submitting thread was in."""

    def __init__(self, ex: Any) -> None:
        self._ex = ex

    def submit(self, fn: Callable[..., Any], /, *args: object, **kwargs: object) -> Any:
        snapshot = context.copy_context()
        return self._ex.submit(snapshot.run, functools.partial(fn, *args, **kwargs))

    def map(self, fn: Callable[..., Any], *iterables: Any, **kwargs: object) -> Any:
        snapshot = context.copy_context()
        wrapped = functools.partial(snapshot.run, fn)
        return self._ex.map(wrapped, *iterables, **kwargs)

    def __getattr__(self, item: str) -> Any:
        return getattr(self._ex, item)

    def __enter__(self) -> _ExecutorContextProxy:
        self._ex.__enter__()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._ex.__exit__(*exc_info)


# ---------------------------------------------------------------------------
# Cross-service propagation passthroughs (already implemented in context.py)
# ---------------------------------------------------------------------------


def inject(headers: dict[str, str]) -> dict[str, str]:
    return context.inject(headers)


def extract(headers: dict[str, str]) -> None:
    ctx = context.extract(headers)
    context.set_context(ctx)


def copy_context() -> Any:
    return context.copy_context()


# ---------------------------------------------------------------------------
# S1.3 part c: record-mode primitives (delegate to record.py/retro.py/audit.py)
# ---------------------------------------------------------------------------


def prompt(template: str, **variables: object) -> record.TrackedStr:
    """Renders AND records per-variable provenance refs (SPEC_2 §7.4). See
    `tracelens.record`'s module docstring for the full digest-index/hook/
    TrackedStr mechanism. Delegates entirely to `record.prompt`."""
    return record.prompt(template, **variables)


def state(scope: str, obj: object) -> None:
    """Spec: SPEC_3 §9.1 `tracelens.state(scope, obj)` — register a state
    scope for checkpointing. Delegates to `record.state`, which
    `checkpoints.registered_scopes()` reads from directly."""
    record.state(scope, obj)


def wrap_memory(store: object, name: str) -> record.MemoryProxy:
    """Spec: SPEC_3 §9.3 COFR wrapper. Delegates to `record.wrap_memory`,
    which `checkpoints.cofr_snapshots()` reads from directly."""
    return record.wrap_memory(store, name)


def now() -> float:
    """Spec: SPEC_2 §7.5 `tracelens.now()`. See `record.now`'s docstring:
    returns the same epoch-seconds float as `time.time()`; emits a
    `clock_read` event in record mode with an active Client, passthrough
    (no event) otherwise."""
    return record.now()


def random(distribution: str = "uniform", **params: object) -> float:
    """Spec: SPEC_2 §7.5 `tracelens.random(distribution=..., **params)`.
    Delegates to `record.random`."""
    return record.random(distribution, **params)


def uuid4() -> Any:
    """Spec: SPEC_2 §7.5 `tracelens.uuid4()`. Delegates to `record.uuid4`."""
    return record.uuid4()


def checkpoint(kind: str = "periodic") -> None:
    """`tracelens.checkpoint(kind="periodic")` (SPEC_3 §9.1): an explicit,
    on-demand checkpoint (SPEC_2 §7.6 `Checkpoint.Kind`: WORKFLOW_START |
    PERIODIC | PRE_SPAN | FINAL — `workflow()` already emits WORKFLOW_START
    automatically, so this call is for the other three kinds). Reuses
    `checkpoints.build_start_checkpoint()`'s state/COFR/env assembly (the same
    registered scopes and COFR snapshots apply regardless of checkpoint kind)
    but overrides `kind` before emitting. No-op (warn-once) when uninitialized;
    never raises into the host app."""
    kind_map = {
        "workflow_start": tlp_pb2.Checkpoint.WORKFLOW_START,
        "periodic": tlp_pb2.Checkpoint.PERIODIC,
        "pre_span": tlp_pb2.Checkpoint.PRE_SPAN,
        "final": tlp_pb2.Checkpoint.FINAL,
    }
    kind_enum = kind_map.get(kind.lower())
    if kind_enum is None:
        _warn_once_generic(f"tracelens.checkpoint(): unknown kind {kind!r}; not emitted")
        return
    if not _is_active():
        _warn_uninitialized_once("tracelens.checkpoint()")
        return
    try:
        checkpoint_msg = checkpoints.build_start_checkpoint()
        checkpoint_msg.kind = kind_enum
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        _warn_once_generic("explicit checkpoint assembly failed")
        return
    _emit_start_checkpoint(checkpoint_msg)


def entrypoint(name: str) -> Callable[[_F], _F]:
    """`@tracelens.entrypoint("support-triage")` (SPEC_3 §9.1): registers a
    function as a Play target for the harnessed replay sandbox. S1.3 scope:
    registration-only (the sandbox/replay runtime that consumes this registry
    lands later) — records `name -> fn` in a process-level registry and
    returns the function UNCHANGED (no wrapping), so decorating a function
    with `@tracelens.entrypoint(...)` never changes its call behavior."""

    def decorator(fn: _F) -> _F:
        _ENTRYPOINT_REGISTRY[name] = fn
        return fn

    return decorator


_ENTRYPOINT_REGISTRY: dict[str, Callable[..., Any]] = {}


# ---------------------------------------------------------------------------
# instrument()/uninstrument() — adapter registry scaffolding (SPEC_3 §11 real
# adapters land in S1.6; S1.3 ships only the registry + a "noop" test adapter)
# ---------------------------------------------------------------------------

_ADAPTER_REGISTRY: dict[str, str] = {
    "noop": "tracelens.integrations.noop",
    "openai": "tracelens_adapters.openai",
    "anthropic": "tracelens_adapters.anthropic",
    "litellm": "tracelens_adapters.litellm",
    "langgraph": "tracelens_adapters.langgraph",
}
_OPTIONAL_ADAPTERS = {"openai", "anthropic", "litellm", "langgraph"}
_installed_adapters: set[str] = set()
_adapter_lock = threading.Lock()


def instrument(*names: str) -> None:
    """`tracelens.instrument("openai", "anthropic", ...)` (SPEC_3 §9.1).
    Unknown adapter name -> `ValueError` (programmer-contract error, raised
    eagerly, matching this module's established convention). Known name ->
    import `tracelens.integrations.<name>` and call its `install()`,
    idempotently (a no-op if already installed)."""
    for name in names:
        if name not in _ADAPTER_REGISTRY:
            raise ValueError(f"tracelens.instrument(): unknown adapter {name!r}")
        with _adapter_lock:
            if name in _installed_adapters:
                continue
            try:
                module = importlib.import_module(_ADAPTER_REGISTRY[name])
            except ImportError:
                if name in _OPTIONAL_ADAPTERS:
                    _warn_once_plain(
                        f"optional adapter {name!r} is not importable; instrumentation is a no-op"
                    )
                    continue
                raise
            module.install()
            is_installed = getattr(module, "is_installed", None)
            if callable(is_installed) and not is_installed():
                continue
            _installed_adapters.add(name)


def uninstrument(*names: str) -> None:
    """Inverse of `instrument()`. Unknown adapter name -> `ValueError`, same
    contract as `instrument()`."""
    for name in names:
        if name not in _ADAPTER_REGISTRY:
            raise ValueError(f"tracelens.uninstrument(): unknown adapter {name!r}")
        with _adapter_lock:
            if name not in _installed_adapters:
                continue
            try:
                module = importlib.import_module(_ADAPTER_REGISTRY[name])
            except ImportError:
                if name in _OPTIONAL_ADAPTERS:
                    _warn_once_plain(
                        f"optional adapter {name!r} is not importable; uninstrument is a no-op"
                    )
                    _installed_adapters.discard(name)
                    continue
                raise
            module.uninstall()
            _installed_adapters.discard(name)


def force_record(trace_id: str | None = None) -> None:
    """`tracelens.force_record()` (SPEC_3 §9.4 "header trigger" stand-in — the
    real HTTP-header integration lands with the server; for now this explicit
    SDK call plays that role). Marks the current trace (or `trace_id`, if
    given) so its retro buffer flushes as RECORD fidelity even on success/no
    other trigger."""
    retro.force_record(trace_id)
