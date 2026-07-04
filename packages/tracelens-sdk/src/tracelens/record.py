"""Record-mode primitives. Spec: SPEC_3 §9.1 (`prompt`/`state`/`wrap_memory`/`now`/
`random`/`uuid4`), §9.3 ("Record mode specifics" — WORKFLOW_START checkpoint
assembly inputs, context-scoped clock/RNG/UUID patches, COFR semantics),
SPEC_2 §7.4 (dataflow provenance / DataRef), §7.5 (nondeterminism capture),
§7.6 (Checkpoints & COFR, the [DECISION] block — COFR is copy-on-first-read,
captured at first read, before any workflow write).

This module never crashes or blocks the host app (CLAUDE.md rule 12):
anything that can fail (JSON-serialization of a var, an unregistrable
state scope, patch install races) degrades to a warn-once no-op, never a
raised exception into caller code.

--- Provenance mechanism (SPEC_2 §7.4), documented end-to-end ---

`tracelens.prompt(template, **variables)` renders `template.format(**variables)`
and wants to record, for each keyword variable that happens to be a value the
SDK captured earlier in this trace, a `DataRef` pointing back at the ORIGINAL
capturing event. The mechanism:

1. Every value the SDK builds (`_build_value_sync` in `tracelens/__init__.py`)
   is digested via `tracelens_core.canonical.digest_json`. We want a
   process-wide (well: per-trace) index from "digest of some value" ->
   "(event_id, field_path) of the event that first captured it". That index
   is `_TRACE_VALUE_INDEX: dict[trace_id, dict[digest_bytes, (event_id, field_path)]]`.

2. `_build_value_sync` itself doesn't know its own event_id (it runs BEFORE
   `make_event()` mints one) or which field of the eventual event body it
   becomes (the same helper builds `call.input`, `result.output`, `old`/`new`
   in StateChange, etc.) So we do NOT hook `_build_value_sync`. Instead we
   hook `_emit_body` in `tracelens/__init__.py` (the one place that DOES know
   the finished event's `event_id`, right after `make_event()` succeeds).
   `_emit_body` calls `record._on_event_built(event)`, which — DEFENSIVELY,
   since only BoundaryCall/BoundaryResult-shaped bodies have this shape —
   reads `getattr(event, event.WhichOneof("body")).call.input.digest` AND
   `...result.output.digest` (when those attribute paths exist) and, for
   whichever is present with a non-empty digest, registers
   `(digest_bytes, event.event_id, "$.call.input")` /
   `(digest_bytes, event.event_id, "$.result.output")` into the CURRENT
   TRACE's index (keyed by `event.trace_id`, not by the ambient context, so
   this stays correct even if `_emit_body` runs on a thread with a different
   context).

   SCOPE, documented clearly per the milestone: this covers `call.input` and
   `result.output` on BoundaryCall/BoundaryResult-shaped bodies ONLY.
   `workflow_start`/`workflow_end`/`log`/`checkpoint`/etc. bodies don't have
   those attribute paths and are silently skipped (`getattr`/try-except,
   never a crash). Both fields are indexed (not just `call.input`) because
   the common end-to-end demo scenario is "a `memory_read`'s VALUE (which
   lives in `MemoryOp.result.output`, since `MemoryOp.call.input` is the keys
   array, not the value) becomes a prompt variable, and the rendered prompt
   becomes a `step`'s `call.input`" — this is exactly what the S1.3
   exit-criterion demo app and its `check.py` verify. Nested composites
   inside a Value, and non-BoundaryCall/BoundaryResult bodies, are NOT
   walked or indexed — a known, documented limitation left to a future
   provenance-sniffer pass (SPEC_2 §7.4 separately describes an opt-in
   "unknown"-transform byte-substring sniffer as future/optional scope,
   distinct from this exact-digest mechanism).

3. `prompt(template, **variables)` computes `template_hash = digest(template
   utf-8 bytes)` (NOT `digest_json` — the template is hashed as a raw string,
   not as a canonicalized JSON value, since it's Python source-level text, not
   a JSON payload; see the `prompt()` docstring for the precise byte input).
   For each variable, if the variable's value is JSON-serializable, we compute
   `digest_json(value)` (the SAME digest function/inputs `_build_value_sync`
   uses for JSON payloads) and look it up in the CURRENT trace's index
   (`context.get_context().trace_id`). A hit produces a `DataRef(event_id=...,
   field_path=..., transform=f"template:{template_hash.hex()}")`. All hits
   across all variables are collected onto the returned `TrackedStr`.

4. `TrackedStr(str)` is a `str` subclass carrying `.derived_from: list[DataRef]`
   as a plain instance attribute (subclassing `str` doesn't let `__init__` add
   fields normally since `str` is immutable, hence the `__new__` pattern).

5. Back in `tracelens/__init__.py`, `_build_value_sync` special-cases
   `isinstance(payload, record.TrackedStr)`: AFTER computing the Value's own
   digest/inline/blob (a `TrackedStr` IS-A `str`, so it canonicalizes and
   digests exactly like any other string — its OWN identity/hash is
   unaffected by carrying provenance), it copies `payload.derived_from` onto
   `value.derived_from`. This is a deliberately top-level-only check: a
   `TrackedStr` NESTED inside a dict/list passed as an event's payload (e.g.
   `step(input={"a": prompt_result})`) is NOT detected — `_build_value_sync`
   only ever sees the top-level Python object, never walks composite
   structures looking for `TrackedStr` instances. This is an explicit, known
   S1.3 limitation (documented again in `__init__.py`).

Index sizing: capped at `_MAX_INDEX_ENTRIES_PER_TRACE` (10_000) entries per
trace, drop-oldest via an `OrderedDict`; a trace's index is also cleared
outright whenever `workflow()` starts a NEW trace under the same `trace_id`
(vanishingly rare — ULIDs don't repeat in practice — but cheap to guard
correctly) is NOT implemented since trace_ids are practically unique; instead
we simply cap total memory via per-trace drop-oldest eviction, which is
sufficient for a single trace's lifetime (the only scope this mechanism needs
to work correctly in, per the milestone).
"""

from __future__ import annotations

import logging
import random as _random_module
import threading
import uuid as _uuid_module
from collections import OrderedDict
from collections.abc import Callable
from typing import TYPE_CHECKING

from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens import context

if TYPE_CHECKING:
    from tracelens.config import Config

logger = logging.getLogger("tracelens")

_warn_once_lock = threading.Lock()
_warned_messages: set[str] = set()


def _warn_once(message: str) -> None:
    with _warn_once_lock:
        if message in _warned_messages:
            return
        _warned_messages.add(message)
    logger.warning("tracelens: %s", message)


# ---------------------------------------------------------------------------
# Provenance digest index (SPEC_2 §7.4) — see module docstring for the full
# end-to-end mechanism.
# ---------------------------------------------------------------------------

_MAX_INDEX_ENTRIES_PER_TRACE = 10_000

_index_lock = threading.Lock()
# trace_id -> OrderedDict[digest_bytes, (event_id, field_path)], insertion order
# == recency order, so "drop oldest" is a cheap popitem(last=False).
_TRACE_VALUE_INDEX: dict[str, OrderedDict[bytes, tuple[str, str]]] = {}

# Hook seam: `tracelens/__init__.py` registers a callable here so this module
# never needs to import `tracelens/__init__.py` at module scope (that would be
# circular — `__init__.py` imports `record` at module level). The hook is
# invoked as `hook(digest_bytes, event_id, field_path)`.
_value_built_hook: Callable[[bytes, str, str], None] | None = None


def register_value_hook(fn: Callable[[bytes, str, str], None] | None) -> None:
    """Install (or clear, with `fn=None`) the value-built hook. Called once
    from `tracelens/__init__.py` at import time; exposed as a function (not a
    bare module attribute assignment) so callers don't need `record.` internals
    knowledge beyond this one seam."""
    global _value_built_hook
    _value_built_hook = fn


def _index_value(trace_id: str | None, digest_bytes: bytes, event_id: str, field_path: str) -> None:
    """Register `digest_bytes -> (event_id, field_path)` in `trace_id`'s index.
    Never raises (CLAUDE.md rule 12): called from the hot-ish emit path."""
    if not trace_id or not digest_bytes:
        return
    try:
        with _index_lock:
            index = _TRACE_VALUE_INDEX.setdefault(trace_id, OrderedDict())
            # Last-write-wins for a given digest, but keep first-seen ordering
            # for eviction purposes: if it already exists, leave its position
            # (cheap heuristic; exact eviction order doesn't affect correctness,
            # only which entries survive the cap under heavy reuse).
            if digest_bytes not in index:
                index[digest_bytes] = (event_id, field_path)
                while len(index) > _MAX_INDEX_ENTRIES_PER_TRACE:
                    index.popitem(last=False)
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        _warn_once("provenance index update failed")


def _lookup_value(trace_id: str | None, digest_bytes: bytes) -> tuple[str, str] | None:
    if not trace_id:
        return None
    with _index_lock:
        index = _TRACE_VALUE_INDEX.get(trace_id)
        if index is None:
            return None
        return index.get(digest_bytes)


def _on_event_built(event: tlp_pb2.Event) -> None:
    """The hook wired from `tracelens/__init__.py`'s `_emit_body`. Defensively
    indexes `<body>.call.input` (and, when present, `<body>.result.output` —
    e.g. `MemoryOp.result.output` is where a `memory_read`'s VALUE actually
    lives, since `MemoryOp.call.input` is the keys array, not the value; see
    module docstring §2) for BoundaryCall/BoundaryResult-shaped bodies ONLY.
    Never raises."""
    try:
        body_case = event.WhichOneof("body")
        if body_case is None:
            return
        body_msg = getattr(event, body_case)

        call = getattr(body_msg, "call", None)
        if call is not None:
            value = getattr(call, "input", None)
            if value is not None and value.digest:
                _index_value(event.trace_id, bytes(value.digest), event.event_id, "$.call.input")

        result = getattr(body_msg, "result", None)
        if result is not None:
            output = getattr(result, "output", None)
            if output is not None and output.digest:
                _index_value(
                    event.trace_id, bytes(output.digest), event.event_id, "$.result.output"
                )
    except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
        _warn_once("provenance indexing failed for an event")


def clear_trace_index(trace_id: str | None) -> None:
    """Drop a trace's provenance index entirely. Not currently wired into
    `workflow()` exit (the index is small and per-trace-keyed, so leaving it
    around is a bounded memory cost, not a correctness issue) but exposed for
    tests and for future cleanup hooks."""
    if not trace_id:
        return
    with _index_lock:
        _TRACE_VALUE_INDEX.pop(trace_id, None)


# ---------------------------------------------------------------------------
# TrackedStr + prompt()
# ---------------------------------------------------------------------------


class TrackedStr(str):
    """A `str` carrying dataflow provenance refs (SPEC_2 §7.4). Returned by
    `tracelens.prompt(...)`. Behaves exactly like a plain `str` everywhere
    (equality, formatting, hashing by value) except it also carries
    `.derived_from: list[tlp_pb2.DataRef]` as a plain instance attribute."""

    derived_from: list[tlp_pb2.DataRef]

    def __new__(cls, value: str, derived_from: list[tlp_pb2.DataRef] | None = None) -> TrackedStr:
        obj = str.__new__(cls, value)
        obj.derived_from = list(derived_from) if derived_from else []
        return obj


def prompt(template: str, **variables: object) -> TrackedStr:
    """Render `template.format(**variables)` (str.format-style) and record
    per-variable provenance (SPEC_2 §7.4). See the module docstring for the
    full digest-index/hook/TrackedStr mechanism.

    `template_hash` is `tracelens_core.canonical.digest(template.encode("utf-8"))`
    — sha256 over the RAW template string's utf-8 bytes (NOT canonicalized
    JSON; the template is source text, not a JSON payload). Replay/UI must
    reproduce this exact hash the same way: `sha256(template.encode("utf-8"))`.

    For each keyword variable: if its value is JSON-serializable, its digest
    is computed the SAME way `_build_value_sync` digests JSON payloads
    (`tracelens_core.canonical.digest_json`), then looked up in the current
    trace's provenance index. A hit contributes a `DataRef(event_id=...,
    field_path=..., transform=f"template:{template_hash.hex()}")`. Variables
    that aren't JSON-serializable, or whose digest isn't found in the index
    (e.g. a literal not previously captured by the SDK), simply contribute no
    ref — this function never raises on account of provenance lookup.
    """
    try:
        rendered = template.format(**variables)
    except Exception:
        # Never crash the host app (rule 12): fall back to the raw template
        # untouched rather than raising out of a record-mode convenience call.
        _warn_once("tracelens.prompt() template.format() failed; returning raw template")
        rendered = template

    template_hash = canonical.digest(template.encode("utf-8"))
    transform = f"template:{template_hash.hex()}"

    trace_id = context.get_context().trace_id
    refs: list[tlp_pb2.DataRef] = []
    for value in variables.values():
        try:
            digest_bytes = canonical.digest_json(value)
        except Exception:  # noqa: BLE001 - not JSON-serializable; skip provenance for this var
            continue
        hit = _lookup_value(trace_id, digest_bytes)
        if hit is None:
            continue
        event_id, field_path = hit
        refs.append(tlp_pb2.DataRef(event_id=event_id, field_path=field_path, transform=transform))

    return TrackedStr(rendered, derived_from=refs)


# ---------------------------------------------------------------------------
# state() — registered state scopes for WORKFLOW_START checkpointing
# ---------------------------------------------------------------------------

_state_lock = threading.Lock()
_REGISTERED_STATE: dict[str, object] = {}


def state(scope: str, obj: object) -> None:
    """Register `obj` under `scope` (SPEC_3 §9.1 `tracelens.state(scope, obj)`).
    Last-write-wins per scope; re-registering the same scope replaces it.
    `checkpoints.registered_scopes()` reads this registry directly."""
    with _state_lock:
        _REGISTERED_STATE[scope] = obj


def registered_scopes() -> dict[str, object]:
    """Snapshot of the current scope -> object registry. `checkpoints.py`'s
    `build_start_checkpoint()` deep-copies each object before building a Value
    from it (so later mutation of the live object never retroactively changes
    what was checkpointed)."""
    with _state_lock:
        return dict(_REGISTERED_STATE)


# ---------------------------------------------------------------------------
# wrap_memory() — COFR (copy-on-first-read) proxy (SPEC_2 §7.6 [DECISION])
# ---------------------------------------------------------------------------

_memory_registry_lock = threading.Lock()
_MEMORY_PROXIES: dict[str, MemoryProxy] = {}


class MemoryProxy:
    """Wraps a dict-like `store`, emitting `memory_read`/`memory_write` events
    via the SAME typed-helper code path `tracelens.memory_read`/`memory_write`
    use, and tracking COFR (copy-on-first-read) entries per SPEC_2 §7.6's
    [DECISION]: "captured at first read, before any workflow write".

    Precise semantics (tested explicitly, all three cases):
    - READ-ONLY key (never written via this proxy): captured into
      `cofr_entries` at first read, as normal.
    - READ-then-WRITE key: COFR captures the value seen at the FIRST read
      (before the subsequent write) — exactly "the world-slice the execution
      observed" at start.
    - WRITE-then-READ key (never read before its first write): COFR must NOT
      capture it at all — by the time it's read, it's already workflow-owned.
      Implemented by checking `key not in written_keys` in the read path: once
      a key has been written via this proxy, it is excluded from COFR capture
      PERMANENTLY (there is no "un-write" in this model).

    KNOWN LIMITATION (S1.3, documented per the milestone): COFR entries are
    scoped per-proxy-INSTANCE, not per-trace. If the same `wrap_memory(...)`
    proxy object is reused across multiple `workflow()` calls, its
    `written_keys`/`cofr_entries` state persists across those calls (the
    second workflow's checkpoint will reflect the first workflow's COFR
    history, which is not per-trace-isolated). Real per-trace COFR scoping is
    deferred to a later stage.
    """

    def __init__(self, store: object, name: str) -> None:
        self._store = store
        self.name = name
        self._written_keys: set[str] = set()
        self._cofr_entries: dict[str, tlp_pb2.Value] = {}
        self._cofr_lock = threading.Lock()
        with _memory_registry_lock:
            _MEMORY_PROXIES[name] = self

    # -- underlying store operation helpers -------------------------------

    def _store_get(self, key: str, default: object = None) -> object:
        if hasattr(self._store, "get"):
            return self._store.get(key, default)
        try:
            return self._store[key]
        except (KeyError, IndexError, TypeError):
            return default

    def _store_contains(self, key: str) -> bool:
        try:
            return key in self._store  # type: ignore[operator]
        except TypeError:
            return False

    def _store_put(self, key: str, value: object) -> None:
        if hasattr(self._store, "put"):
            self._store.put(key, value)
        else:
            self._store[key] = value  # type: ignore[index]

    def _store_delete(self, key: str) -> None:
        if hasattr(self._store, "delete"):
            self._store.delete(key)
        else:
            del self._store[key]  # type: ignore[attr-defined]

    # -- COFR bookkeeping ---------------------------------------------------

    def _maybe_capture_cofr(self, key: str, value: object) -> None:
        """First-read-before-any-write capture (SPEC_2 §7.6 [DECISION]).
        Never raises: an unserializable value simply isn't captured into COFR
        (the memory_read event itself still emits normally via the typed
        helper, which has its own capture_content/degradation handling)."""
        with self._cofr_lock:
            if key in self._written_keys:
                return  # written before its first read -> excluded permanently
            if key in self._cofr_entries:
                return  # already captured at an earlier first-read
            try:
                from tracelens_core.values import build_value_sync

                self._cofr_entries[key] = build_value_sync(value, "application/json")
            except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
                _warn_once(f"COFR capture failed for memory store {self.name!r} key {key!r}")

    def cofr_snapshot(self) -> dict[str, tlp_pb2.Value]:
        with self._cofr_lock:
            return dict(self._cofr_entries)

    # -- public dict-like surface -------------------------------------------

    def get(self, key: str, default: object = None) -> object:
        value = self._store_get(key, default)
        hit = self._store_contains(key)
        self._maybe_capture_cofr(key, value)
        import tracelens

        tracelens.memory_read(self.name, key, value, hit=hit)
        return value

    def __getitem__(self, key: str) -> object:
        return self.get(key)

    def put(self, key: str, value: object) -> None:
        with self._cofr_lock:
            self._written_keys.add(key)
        self._store_put(key, value)
        import tracelens

        tracelens.memory_write(self.name, key, value)

    def __setitem__(self, key: str, value: object) -> None:
        self.put(key, value)

    def delete(self, key: str) -> None:
        with self._cofr_lock:
            self._written_keys.add(key)
        self._store_delete(key)
        import tracelens

        tracelens.memory_write(self.name, key, None)

    def __contains__(self, key: str) -> bool:
        return self._store_contains(key)


def wrap_memory(store: object, name: str) -> MemoryProxy:
    """`tracelens.wrap_memory(store, name)` (SPEC_3 §9.1/§9.3). Registers the
    returned `MemoryProxy` into a module-level registry keyed by `name` so
    `checkpoints.cofr_snapshots()` can find it at WORKFLOW_START time."""
    return MemoryProxy(store, name)


def cofr_snapshots() -> dict[str, dict[str, tlp_pb2.Value]]:
    """`{store_name: {key: Value}}` across all `wrap_memory(...)` proxies ever
    created (module-level registry). Read by `checkpoints.cofr_snapshots()`."""
    with _memory_registry_lock:
        proxies = dict(_MEMORY_PROXIES)
    return {name: proxy.cofr_snapshot() for name, proxy in proxies.items()}


# ---------------------------------------------------------------------------
# now() / random() / uuid4() — record-mode primitives (SPEC_2 §7.5)
# ---------------------------------------------------------------------------


def _active_client_and_config() -> tuple[object, Config | None]:
    import tracelens

    return tracelens._client, tracelens._config


def _in_record_mode_and_active() -> bool:
    client, cfg = _active_client_and_config()
    return client is not None and cfg is not None and cfg.mode == "record"


def now() -> float:
    """`tracelens.now()` returns the same epoch-seconds float as `time.time()`,
    per its role as `time.time`'s captured counterpart (NOT a datetime — this
    is a deliberate, documented choice so the captured value round-trips
    losslessly through `google.protobuf.Timestamp.FromSeconds`-style
    conversions used elsewhere in the codebase).

    Record mode + active Client: emits a `clock_read` event (boundary_id
    "clock:system", NONDETERMINISTIC/READ) and returns the real value. Observe
    mode (or uninitialized): passthrough — real value, no event ("observe
    mode: no events, just passthrough")."""
    import time

    value = time.time()
    if _in_record_mode_and_active():
        _emit_clock_read(value)
    return value


def _emit_clock_read(value: float) -> None:
    from google.protobuf import timestamp_pb2

    import tracelens

    tracelens._emit_register_boundary_once(
        "clock:system",
        determinism="nondeterministic",
        effect="read",
        source="dynamic",
    )
    ts = timestamp_pb2.Timestamp()
    ts.FromNanoseconds(int(value * 1e9))
    tracelens._emit_body(
        "clock_read",
        tlp_pb2.ClockRead(
            call=tlp_pb2.BoundaryCall(
                boundary_id="clock:system",
                invocation_index=context.next_invocation_index("clock:system"),
            ),
            value=ts,
        ),
        determinism="nondeterministic",
        effect="read",
    )


_SUPPORTED_DISTRIBUTIONS = ("uniform", "gauss")


def random(distribution: str = "uniform", **params: object) -> float:
    """`tracelens.random(distribution="uniform", **params)` (SPEC_2 §7.5 `rng`
    row: SEEDED/PURE). Supports `"uniform"` (`low`/`high`, default 0.0/1.0)
    and `"gauss"` (`mu`/`sigma`, default 0.0/1.0) minimally; anything else
    falls back to `uniform` with a warn-once (never crashes).

    Record mode + active Client: emits a `random_draw` event (boundary_id
    "rng:default"). Observe mode (or uninitialized): passthrough, no event."""
    value = _draw(distribution, params)
    if _in_record_mode_and_active():
        _emit_random_draw(distribution, params, value)
    return value


def _draw(distribution: str, params: dict[str, object]) -> float:
    if distribution == "uniform":
        low = float(params.get("low", 0.0))  # type: ignore[arg-type]
        high = float(params.get("high", 1.0))  # type: ignore[arg-type]
        return _random_module.uniform(low, high)
    if distribution == "gauss":
        mu = float(params.get("mu", 0.0))  # type: ignore[arg-type]
        sigma = float(params.get("sigma", 1.0))  # type: ignore[arg-type]
        return _random_module.gauss(mu, sigma)
    _warn_once(
        f"tracelens.random(): unsupported distribution {distribution!r}; falling back to uniform"
    )
    low = float(params.get("low", 0.0))  # type: ignore[arg-type]
    high = float(params.get("high", 1.0))  # type: ignore[arg-type]
    return _random_module.uniform(low, high)


def _emit_random_draw(distribution: str, params: dict[str, object], value: float) -> None:
    import tracelens

    capture_content = tracelens._capture_content()
    tracelens._emit_register_boundary_once(
        "rng:default",
        determinism="seeded",
        effect="pure",
        source="dynamic",
    )
    tracelens._emit_body(
        "random_draw",
        tlp_pb2.RandomDraw(
            call=tlp_pb2.BoundaryCall(
                boundary_id="rng:default",
                invocation_index=context.next_invocation_index("rng:default"),
            ),
            distribution=distribution,
            params=tracelens._build_value_sync(dict(params), capture_content=capture_content),
            drawn=tracelens._build_value_sync(value, capture_content=capture_content),
        ),
        determinism="seeded",
        effect="pure",
    )


def uuid4() -> _uuid_module.UUID:
    """`tracelens.uuid4()` (SPEC_2 §7.5 `uuid` row: NONDETERMINISTIC/PURE,
    boundary_id "uuid:default" — a documented extension of the
    `<class>:<namespace>.<name>` naming scheme with class=`uuid`, matching the
    `clock:system`/`rng:default` convention).

    Record mode + active Client: emits a `uuid_gen` event. Observe mode (or
    uninitialized): passthrough, no event."""
    value = _uuid_module.uuid4()
    if _in_record_mode_and_active():
        _emit_uuid_gen(value)
    return value


def _emit_uuid_gen(value: _uuid_module.UUID) -> None:
    import tracelens

    tracelens._emit_register_boundary_once(
        "uuid:default",
        determinism="nondeterministic",
        effect="pure",
        source="dynamic",
    )
    tracelens._emit_body(
        "uuid_gen",
        tlp_pb2.UuidGen(
            call=tlp_pb2.BoundaryCall(
                boundary_id="uuid:default",
                invocation_index=context.next_invocation_index("uuid:default"),
            ),
            value=str(value),
        ),
        determinism="nondeterministic",
        effect="pure",
    )


# ---------------------------------------------------------------------------
# Context-scoped monkeypatches (SPEC_3 §9.3: "Clock/RNG/UUID patches are
# context-scoped (only inside workflow context)").
#
# These patches are GLOBAL (they replace `time.time` / `random.random` /
# `uuid.uuid4` process-wide, not per-thread) but their EFFECT is context-
# scoped: the patched functions check the AMBIENT contextvars-based context
# (`context.get_context().trace_id is not None`) and the CURRENTLY-active
# config's mode (read lazily via `tracelens._config`, not frozen at install
# time) on EVERY call, so behavior always reflects "am I, right now, inside an
# active workflow, in record mode" — not whatever was true when
# `install_patches()` ran. This is a common source of confusion (a "global
# patch" sounds like it should behave uniformly everywhere) so it's
# documented here explicitly: installed once at `tracelens.init()`, removed
# once at `tracelens.shutdown()`, but every individual call re-checks context.
# ---------------------------------------------------------------------------

_patched = False
_patch_lock = threading.Lock()
_original_time_time: Callable[[], float] | None = None
_original_random_random: Callable[[], float] | None = None
_original_uuid4: Callable[[], _uuid_module.UUID] | None = None


def _patched_time() -> float:
    import time

    if _in_record_mode_and_active() and context.get_context().trace_id is not None:
        value = time.time() if _original_time_time is None else _original_time_time()
        _emit_clock_read(value)
        return value
    assert _original_time_time is not None
    return _original_time_time()


def _patched_random() -> float:
    if _in_record_mode_and_active() and context.get_context().trace_id is not None:
        value = _draw("uniform", {"low": 0.0, "high": 1.0})
        _emit_random_draw("uniform", {"low": 0.0, "high": 1.0}, value)
        return value
    assert _original_random_random is not None
    return _original_random_random()


def _patched_uuid4() -> _uuid_module.UUID:
    if _in_record_mode_and_active() and context.get_context().trace_id is not None:
        value = _uuid_module.uuid4() if _original_uuid4 is None else _original_uuid4()
        _emit_uuid_gen(value)
        return value
    assert _original_uuid4 is not None
    return _original_uuid4()


def install_patches(config: Config) -> None:
    """Install the opt-in `patch_time`/`patch_random`/`patch_uuid` monkeypatches
    per `config`. Idempotent (guarded by `_patched`): calling this twice
    without an intervening `remove_patches()` never double-wraps. Wired from
    the end of `tracelens.init()`."""
    global _patched, _original_time_time, _original_random_random, _original_uuid4
    import random as random_stdlib
    import time
    import uuid as uuid_stdlib

    with _patch_lock:
        if _patched:
            return
        if config.patch_time and time.time is not _patched_time:
            _original_time_time = time.time
            time.time = _patched_time  # type: ignore[assignment]
        if config.patch_random and random_stdlib.random is not _patched_random:
            _original_random_random = random_stdlib.random
            random_stdlib.random = _patched_random  # type: ignore[assignment]
        if config.patch_uuid and uuid_stdlib.uuid4 is not _patched_uuid4:
            _original_uuid4 = uuid_stdlib.uuid4
            uuid_stdlib.uuid4 = _patched_uuid4  # type: ignore[assignment]
        _patched = True


def remove_patches() -> None:
    """Restore the original `time.time`/`random.random`/`uuid.uuid4` (exact
    identity restoration, using the references saved at install time — never
    calls the patched function recursively). Wired from the start of
    `tracelens.shutdown()`. Safe to call even if patches were never installed."""
    global _patched, _original_time_time, _original_random_random, _original_uuid4
    import random as random_stdlib
    import time
    import uuid as uuid_stdlib

    with _patch_lock:
        if not _patched:
            return
        if _original_time_time is not None and time.time is _patched_time:
            time.time = _original_time_time  # type: ignore[assignment]
        if _original_random_random is not None and random_stdlib.random is _patched_random:
            random_stdlib.random = _original_random_random  # type: ignore[assignment]
        if _original_uuid4 is not None and uuid_stdlib.uuid4 is _patched_uuid4:
            uuid_stdlib.uuid4 = _original_uuid4  # type: ignore[assignment]
        _original_time_time = None
        _original_random_random = None
        _original_uuid4 = None
        _patched = False
