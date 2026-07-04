"""HTTP transport. Spec: SPEC_3 §9.2 (`POST /v1/events`, gzip, auth header);
SPEC_4 §12 (`POST /v1/events`: <=1000 events, <=8 MiB gzipped, protobuf or JSON).

Wire format (resolved in S1.4): the primary wire format is a serialized
`tlp.v2.EventBatch` protobuf message (proto/tlp/v2/tlp.proto, additive per
CLAUDE.md rule 13), gzip-compressed, sent as `Content-Type:
application/x-protobuf` + `Content-Encoding: gzip`. This replaces the interim
JSON-array-only mode that shipped in S1.2/S1.3 (tracked then as "binary batch
framing deferred to S1.4").

A debug JSON mode remains available via `json_mode=True`: a JSON array of
proto3-JSON-encoded events (`google.protobuf.json_format.MessageToDict` per
event), still gzip-compressed, sent as `Content-Type: application/json` +
`Content-Encoding: gzip`. This dialect is useful for humans reading spool/
debug dumps and is accepted by the server per SPEC_4 §12 ("protobuf or JSON").
"""

from __future__ import annotations

import gzip
import json
import logging

import httpx
from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens.transports import PermanentTransportError, TransientTransportError
from tracelens.transports.file import FileTransport

_RETRYABLE_STATUS = {429}
logger = logging.getLogger("tracelens")


class HttpTransport:
    """POSTs a batch to `{endpoint}/v1/events`. Falls back to the file spool
    (SPEC_1 §4.1) once the client's retry budget for a batch is exhausted —
    the fallback itself is invoked by the client (see client.py), not here;
    this class only classifies+raises so the caller can decide.

    Wire format: protobuf `EventBatch` (default) or debug JSON array
    (`json_mode=True`), always gzip'd.
    """

    def __init__(
        self,
        config: object,
        timeout_s: float = 10.0,
        json_mode: bool = False,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._endpoint: str = getattr(config, "endpoint", "http://localhost:9090")
        self._api_key: str | None = getattr(config, "api_key", None)
        self._timeout_s = timeout_s
        self._json_mode = json_mode
        self._client = httpx.Client(timeout=timeout_s, transport=transport)
        self.partial_rejections = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json" if self._json_mode else "application/x-protobuf",
            "Content-Encoding": "gzip",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _encode(self, batch: list[tlp_pb2.Event]) -> bytes:
        if self._json_mode:
            return json.dumps(
                [MessageToDict(evt, preserving_proto_field_name=True) for evt in batch]
            ).encode("utf-8")
        return tlp_pb2.EventBatch(events=batch).SerializeToString()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        body = self._encode(batch)
        compressed = gzip.compress(body)

        url = f"{self._endpoint.rstrip('/')}/v1/events"
        try:
            response = self._client.post(url, content=compressed, headers=self._headers())
        except httpx.HTTPError as exc:
            raise TransientTransportError(str(exc)) from exc

        status = response.status_code
        if status // 100 == 5 or status in _RETRYABLE_STATUS:
            raise TransientTransportError(f"HTTP {status} from {url}: {response.text[:500]}")
        if status // 100 == 4:
            raise PermanentTransportError(f"HTTP {status} from {url}: {response.text[:500]}")
        if status == 207:
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            rejected = payload.get("rejected") if isinstance(payload, dict) else None
            if isinstance(rejected, list) and rejected:
                self.partial_rejections += len(rejected)
                logger.warning(
                    "tracelens: ingest accepted batch with %s rejected event(s): %s",
                    len(rejected),
                    rejected[:3],
                )

    def close(self) -> None:
        self._client.close()


class HttpWithSpoolFallback:
    """Wraps HttpTransport: on TransientTransportError (retries already
    exhausted by the caller) or PermanentTransportError, spool the batch to
    disk instead of dropping it silently (SPEC_1 §4.1). The client's retry
    loop calls `send()` on the plain HttpTransport for the retry attempts;
    this wrapper is used for the final "give up" step so partial availability
    never means data loss on the wire's fault, only on disk being full."""

    def __init__(self, http: HttpTransport, spool: FileTransport | None = None) -> None:
        self._http = http
        self._spool = spool or FileTransport()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        try:
            self._http.send(batch)
        except (TransientTransportError, PermanentTransportError):
            self._spool.send(batch)
