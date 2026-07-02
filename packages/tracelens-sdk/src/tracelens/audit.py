"""Socket audit. Spec: SPEC_3 §9.3 ("Socket audit: `sys.addaudithook` observer
flags connect() calls not attributable to an active instrumented boundary ->
score deduction with stack location"), CLAUDE.md's "uninstrumented socket -25"
deduction, and SPEC_2 §7.5 amendment A-R1.10 ("Uninstrumented I/O evidence":
new POINT event `UninstrumentedIO {file, line, host, detail}` replaces the
log-warn convention, so the score's UNINSTRUMENTED_NETWORK deduction always
carries an actionable fix path). The human-readable warn-once log is kept
alongside the typed event for existing log-based tooling.

`sys.addaudithook` hooks CANNOT be removed once installed — this module
installs its hook exactly once, at import time, and every subsequent call
consults cheap module-level flags (config.socket_audit / config.mode / ambient
workflow context) FIRST so the near-zero-overhead common case (audit disabled,
or the event isn't "socket.connect") short-circuits immediately.

"Boundary active" attribution: `boundary_enter()`/`boundary_exit()` (and the
`boundary_active()` contextmanager wrapping them) maintain a module-level
nesting counter `_active_boundary_depth`. Wired from `step()` in
`tracelens/__init__.py` — enter at start, exit in `finally` — since `step()`
is the one call site the milestone names explicitly ("step/typed-helper/model
spans"). Wiring every individual typed helper is explicitly OUT OF SCOPE for
S1.3: none of them perform real I/O in this codebase yet (adapters that do
real network calls land in S1.6, and each of THOSE call sites is the one that
will need its own `boundary_active()` bracket at that point).

When a `socket.connect` fires while NOT attributable (`_active_boundary_depth
== 0`), we walk the call stack (`sys._getframe`) skipping frames whose
`co_filename` is this module or `tracelens/__init__.py`, and take the first
non-matching frame as the "external" (offending) caller site. Facts are
deduplicated per-trace by `(file, line)` — only the FIRST occurrence at a given
site emits a warn log event; the fact itself is still recorded (deduplicated)
for `audit_facts()` regardless.
"""

from __future__ import annotations

import sys
import threading
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

_SKIP_FILENAME_MARKERS = (
    str(Path("tracelens") / "audit.py"),
    str(Path("tracelens") / "__init__.py"),
)

_depth_lock = threading.Lock()
_active_boundary_depth = 0

_facts_lock = threading.Lock()
# trace_id -> set of (file, line) already recorded, for dedupe.
_TRACE_FACTS: dict[str, set[tuple[str, int]]] = defaultdict(set)


def boundary_enter() -> None:
    global _active_boundary_depth
    with _depth_lock:
        _active_boundary_depth += 1


def boundary_exit() -> None:
    global _active_boundary_depth
    with _depth_lock:
        if _active_boundary_depth > 0:
            _active_boundary_depth -= 1


@contextmanager
def boundary_active():
    """`with tracelens.audit.boundary_active(): ...` — marks the wrapped block
    as an attributable instrumented boundary, so any `socket.connect` inside
    it is NOT flagged as uninstrumented. Supports nesting."""
    boundary_enter()
    try:
        yield
    finally:
        boundary_exit()


def _is_attributable() -> bool:
    with _depth_lock:
        return _active_boundary_depth > 0


def _find_external_frame() -> tuple[str, int] | None:
    """Walk the call stack from the audit hook's own frame upward, skipping
    frames inside this module or `tracelens/__init__.py`, and return the first
    non-matching frame's (file, line). `sys._getframe(0)` is this function's
    own frame; we start from its caller (`_on_audit_event`) and walk
    `f_back`."""
    frame = sys._getframe(1) if hasattr(sys, "_getframe") else None
    while frame is not None:
        filename = frame.f_code.co_filename
        if not any(marker in filename for marker in _SKIP_FILENAME_MARKERS):
            return filename, frame.f_lineno
        frame = frame.f_back
    return None


def audit_facts(trace_id: str | None = None) -> list[dict]:
    """Collected `{"file":..., "line":...}` facts for `trace_id` (default:
    current trace)."""
    if trace_id is None:
        from tracelens import context

        trace_id = context.get_context().trace_id
    if trace_id is None:
        return []
    with _facts_lock:
        facts = sorted(_TRACE_FACTS.get(trace_id, ()))
    return [{"file": f, "line": line} for f, line in facts]


def _gating_ok() -> tuple[bool, str | None]:
    """Returns (ok, trace_id). ok is True iff socket_audit is enabled on the
    active config AND its mode is "record" AND we're inside an active
    workflow context."""
    import tracelens
    from tracelens import context

    cfg = tracelens._config
    if cfg is None or not getattr(cfg, "socket_audit", False):
        return False, None
    if cfg.mode != "record":
        return False, None
    trace_id = context.get_context().trace_id
    if trace_id is None:
        return False, None
    return True, trace_id


def _on_audit_event(event_name: str, args: tuple) -> None:
    """Installed via `sys.addaudithook`. Cheapest possible early-return for
    every non-"socket.connect" event, which is the overwhelming majority of
    audit events in any process."""
    if event_name != "socket.connect":
        return
    ok, trace_id = _gating_ok()
    if not ok or trace_id is None:
        return
    if _is_attributable():
        return

    site = _find_external_frame()
    if site is None:
        return
    file, line = site
    with _facts_lock:
        seen = _TRACE_FACTS[trace_id]
        if (file, line) in seen:
            return  # already recorded (and already warned) for this trace
        seen.add((file, line))

    host = _extract_host(args)
    _emit_uninstrumented_io(file, line, host)


def _extract_host(args: tuple) -> str:
    """Best-effort extraction of the connect target's host from the
    `socket.connect` audit event's `args` -- `(socket_obj, address)`, where
    `address` is `(host, port)` for AF_INET/AF_INET6 or a path string for
    AF_UNIX. Never raises: any unexpected shape just yields ''."""
    try:
        address = args[1]
    except (IndexError, TypeError):
        return ""
    if isinstance(address, tuple) and address:
        return str(address[0])
    if isinstance(address, (str, bytes)):
        return address.decode() if isinstance(address, bytes) else address
    return ""


def _emit_uninstrumented_io(file: str, line: int, host: str) -> None:
    """A-R1.10: emit the typed `UninstrumentedIO` POINT event so the score's
    UNINSTRUMENTED_NETWORK deduction always carries an actionable fix path
    (SPEC_2 §7.5 amended, replacing the log-warn-only convention). The
    human-readable warn-once log side is kept (via `tracelens.log`) so
    existing log-based tooling/dashboards still see a readable message."""
    detail = f"uninstrumented socket.connect at {file}:{line}"
    try:
        from tracelens_core.generated.tlp.v2 import tlp_pb2

        import tracelens

        tracelens._emit_body(
            "uninstrumented_io",
            tlp_pb2.UninstrumentedIO(file=file, line=line, host=host, detail=detail),
            phase="point",
            determinism="nondeterministic",
            effect="external",
        )
    except Exception:  # noqa: BLE001 - audit hook must never crash the host app (rule 12)
        pass

    _warn_uninstrumented(file, line)


def _warn_uninstrumented(file: str, line: int) -> None:
    try:
        import tracelens

        tracelens.log(
            "warn",
            f"uninstrumented socket.connect at {file}:{line}",
            data={"file": file, "line": line},
        )
    except Exception:  # noqa: BLE001 - audit hook must never crash the host app (rule 12)
        pass


_hook_installed = False
_hook_install_lock = threading.Lock()


def _install_hook_once() -> None:
    global _hook_installed
    with _hook_install_lock:
        if _hook_installed:
            return
        sys.addaudithook(_on_audit_event)
        _hook_installed = True


# Installed once at import time (module-level): sys.addaudithook cannot be
# removed later, so the hook must consult the module-level gating flags on
# every invocation instead of being installed/uninstalled per-config.
_install_hook_once()
