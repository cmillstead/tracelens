"""Client: bounded queue + background flusher. Spec: SPEC_3 §9.2.

Design constraint (binding): `emit()` is append-to-deque + counter increments
ONLY — no serialization, no locks beyond GIL-safe deque ops, no I/O.
Serialization and all transport I/O happen in the flusher thread. This is what
makes CLAUDE.md rule 12 ("SDK must never crash or block the host app") hold
under load: the host thread's cost per emit is O(1) and allocation-light.
"""

from __future__ import annotations

import atexit
import logging
import os
import threading
import time
from collections import deque

from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens.config import Config
from tracelens.transports import (
    PermanentTransportError,
    TransientTransportError,
    Transport,
    build_transport,
)
from tracelens.transports.file import FileTransport

logger = logging.getLogger("tracelens")

# CLAUDE.md Key Numbers / SPEC_3 §9.2: batch 500 events / 4 MiB / 0.5 s.
DEFAULT_MAX_BATCH_EVENTS = 500
DEFAULT_MAX_BATCH_BYTES = 4 * 1024 * 1024
DEFAULT_FLUSH_INTERVAL_S = 0.5
DEFAULT_ATEXIT_FLUSH_TIMEOUT_S = 2.0

_RETRY_DELAYS_S = (0.5, 2.0, 8.0)  # SPEC_3 §9.2: retries 3x exponential


class Client:
    """Owns the bounded event queue, the background flusher thread, and
    lifecycle (atexit flush, fork safety, explicit flush/shutdown).

    Thread-safety model: `emit()` may be called from any thread. `deque` append
    and `popleft` are individually atomic under the GIL, so the hot path needs
    no additional locking. The dropped-events counter uses a plain int guarded
    by a small lock only because increments happen from arbitrary caller
    threads AND are read+reset from the flusher thread; the lock is uncontended
    in the common case and cheap either way.
    """

    def __init__(
        self,
        config: Config,
        transport: Transport | None = None,
        *,
        max_batch_events: int = DEFAULT_MAX_BATCH_EVENTS,
        max_batch_bytes: int = DEFAULT_MAX_BATCH_BYTES,
        retry_delays_s: tuple[float, ...] = _RETRY_DELAYS_S,
    ) -> None:
        self._config = config
        self._queue: deque[tlp_pb2.Event] = deque(maxlen=config.max_queue)
        self._queue_lock = threading.Lock()  # guards deque mutation ordering vs len() checks
        self._dropped_lock = threading.Lock()
        self._dropped_events = 0

        self._max_batch_events = max_batch_events
        self._max_batch_bytes = max_batch_bytes
        self._flush_interval_s = config.flush_interval_s or DEFAULT_FLUSH_INTERVAL_S
        # SPEC_3 §9.2: retries 3x exponential (0.5/2/8s in production); tests
        # may inject faster delays to keep the suite quick without changing
        # retry COUNT semantics.
        self._retry_delays_s = retry_delays_s

        self._transport = (
            transport if transport is not None else build_transport(config.transport, config=config)
        )
        self._spool = FileTransport()

        self._warned_4xx_once = False
        self._warn_lock = threading.Lock()

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._flush_done = threading.Event()  # set by flusher after each cycle; used by flush()
        self._thread: threading.Thread | None = None
        self._shutdown_lock = threading.Lock()
        self._shut_down = False

        self._start_thread()
        atexit.register(self._atexit_flush)
        try:
            os.register_at_fork(after_in_child=self._after_fork)
        except AttributeError:
            pass  # not available on this platform (e.g. Windows); best-effort

    # ------------------------------------------------------------------
    # emit path — MUST stay non-blocking, allocation-light, exception-safe
    # ------------------------------------------------------------------

    def emit(self, event: tlp_pb2.Event) -> None:
        """Append `event` to the queue. Never raises (CLAUDE.md rule 12): any
        unexpected error here is caught and warned-once rather than propagated
        to the host app."""
        try:
            with self._queue_lock:
                was_full = len(self._queue) == (self._queue.maxlen or 0)
                self._queue.append(event)
                if was_full:
                    self._incr_dropped()
        except Exception:  # noqa: BLE001 - emit path must never crash the host app
            self._warn_once("emit failed unexpectedly; event dropped", exc_info=True)

    def _incr_dropped(self) -> None:
        with self._dropped_lock:
            self._dropped_events += 1

    def _take_and_reset_dropped(self) -> int:
        with self._dropped_lock:
            n = self._dropped_events
            self._dropped_events = 0
            return n

    # ------------------------------------------------------------------
    # background flusher
    # ------------------------------------------------------------------

    def _start_thread(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_flusher, name="tracelens-flusher", daemon=True
        )
        self._thread.start()

    def _run_flusher(self) -> None:
        while not self._stop_event.is_set():
            triggered = self._wake_event.wait(timeout=self._flush_interval_s)
            self._wake_event.clear()
            try:
                self._flush_once()
            except Exception:  # noqa: BLE001 - flusher must never kill the daemon thread
                self._warn_once("flusher cycle failed unexpectedly", exc_info=True)
            finally:
                self._flush_done.set()
            if triggered and self._stop_event.is_set():
                break

    def _drain_batch(self) -> list[tlp_pb2.Event]:
        """Pop up to max_batch_events / max_batch_bytes worth of events off the
        front of the queue. Called only from the flusher thread."""
        batch: list[tlp_pb2.Event] = []
        size = 0
        with self._queue_lock:
            while self._queue and len(batch) < self._max_batch_events:
                evt = self._queue[0]
                evt_size = evt.ByteSize()
                if batch and size + evt_size > self._max_batch_bytes:
                    break
                batch.append(self._queue.popleft())
                size += evt_size
        return batch

    def _flush_once(self) -> None:
        while True:
            batch = self._drain_batch()
            if not batch:
                return
            dropped = self._take_and_reset_dropped()
            self._send_with_retry(batch, dropped_events=dropped)

    def _send_with_retry(self, batch: list[tlp_pb2.Event], *, dropped_events: int) -> None:
        # "attached to the NEXT successful batch as attribute dropped_events":
        # stash on the first event's attributes map so it rides along with the
        # batch regardless of which transport ships it.
        if dropped_events:
            batch[0].attributes["dropped_events"].n = float(dropped_events)

        last_exc: Exception | None = None
        for delay in (0.0, *self._retry_delays_s):
            if delay:
                time.sleep(delay)
            try:
                self._transport.send(batch)
                return
            except PermanentTransportError as exc:
                self._warn_once(f"transport rejected batch (4xx), dropping: {exc}")
                return
            except TransientTransportError as exc:
                last_exc = exc
                continue
            except Exception as exc:  # noqa: BLE001 - unknown transport errors are transient-ish
                last_exc = exc
                continue

        # Retries exhausted on a transient error: spool to disk rather than
        # drop (SPEC_1 §4.1), then warn once.
        self._warn_once(f"transport failed after retries, spooling to disk: {last_exc}")
        try:
            self._spool.send(batch)
        except Exception:  # noqa: BLE001 - never let spool failure crash the flusher
            self._warn_once("spool fallback failed; batch dropped", exc_info=True)

    def _warn_once(self, message: str, *, exc_info: bool = False) -> None:
        if self._config.on_error != "warn":
            return
        with self._warn_lock:
            logger.warning("tracelens: %s", message, exc_info=exc_info)

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def flush(self, timeout_s: float = 5.0) -> bool:
        """Block (from the CALLING thread, not the host's hot path) until the
        queue has been drained at least once, or timeout. Returns True if the
        queue was empty at the end of the wait."""
        deadline = time.monotonic() + timeout_s
        self._flush_done.clear()
        self._wake_event.set()
        while time.monotonic() < deadline:
            if self._flush_done.wait(timeout=max(0.0, deadline - time.monotonic())):
                with self._queue_lock:
                    empty = len(self._queue) == 0
                if empty:
                    return True
                self._flush_done.clear()
                self._wake_event.set()
            else:
                break
        with self._queue_lock:
            return len(self._queue) == 0

    def shutdown(self, timeout_s: float = DEFAULT_ATEXIT_FLUSH_TIMEOUT_S) -> None:
        with self._shutdown_lock:
            if self._shut_down:
                return
            self._shut_down = True
        self.flush(timeout_s=timeout_s)
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)

    def _atexit_flush(self) -> None:
        try:
            self.shutdown(timeout_s=DEFAULT_ATEXIT_FLUSH_TIMEOUT_S)
        except Exception:  # noqa: BLE001 - atexit hooks must never raise
            pass

    def _after_fork(self) -> None:
        """Re-arm the flusher thread in the child after os.fork(); the parent's
        thread object is gone (threads don't survive fork) so we must start a
        fresh one. Also clear the queue: events queued pre-fork belong to the
        parent's in-flight batch and would otherwise be double-shipped by both
        processes (SPEC_3 §9.2 fork-safety)."""
        with self._queue_lock:
            self._queue.clear()
        with self._dropped_lock:
            self._dropped_events = 0
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._flush_done = threading.Event()
        self._shut_down = False
        self._start_thread()

    @property
    def pending(self) -> int:
        with self._queue_lock:
            return len(self._queue)
