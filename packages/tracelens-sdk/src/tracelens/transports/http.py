"""HTTP transport. Spec: SPEC_3 §9.2 (`POST /v1/events`, gzip, auth header);
SPEC_4 §12 (`POST /v1/events`: <=1000 events, <=8 MiB gzipped, protobuf or JSON).

Wire format note (deviation from the naive reading of §9.2): tlp.proto (S1.2
scaffold) does not define a `Batch`/`EventBatch` wrapper message, so there is no
single protobuf value that "is" a batch to serialize as `application/x-protobuf`.
Per SPEC_4 §12 the ingestion endpoint explicitly accepts "protobuf or JSON" for
individual events; the simplest spec-compliant implementation of a *batch* today
is a JSON array of proto3-JSON-encoded events (`google.protobuf.json_format.
MessageToDict` per event), gzip-compressed, `Content-Type: application/json`,
`Content-Encoding: gzip`. Binary batch framing (a real `Batch` message, additive
per CLAUDE.md rule 13) is deferred to S1.4 when the server side lands — tracked
here rather than invented silently.
"""

from __future__ import annotations

import gzip
import json

import httpx
from google.protobuf.json_format import MessageToDict
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens.transports import PermanentTransportError, TransientTransportError
from tracelens.transports.file import FileTransport

_RETRYABLE_STATUS = {429}


class HttpTransport:
    """POSTs a batch to `{endpoint}/v1/events`. Falls back to the file spool
    (SPEC_1 §4.1) once the client's retry budget for a batch is exhausted —
    the fallback itself is invoked by the client (see client.py), not here;
    this class only classifies+raises so the caller can decide."""

    def __init__(self, config: object, timeout_s: float = 10.0) -> None:
        self._endpoint: str = getattr(config, "endpoint", "http://localhost:9090")
        self._api_key: str | None = getattr(config, "api_key", None)
        self._timeout_s = timeout_s
        self._client = httpx.Client(timeout=timeout_s)

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        body = json.dumps(
            [MessageToDict(evt, preserving_proto_field_name=True) for evt in batch]
        ).encode("utf-8")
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
        # 2xx (incl. the 207 partial-failure shape from SPEC_4 §12) is success
        # from the transport's point of view; partial-failure accounting is a
        # server-observability concern, not a retry trigger.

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
