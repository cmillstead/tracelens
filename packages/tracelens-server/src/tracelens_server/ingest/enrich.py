"""Ingest-time enrichment. Spec: SPEC_4 §12 ("enrichment: stamp received_at;
compute cost_usd from pricing.json by provider+model_snapshot if missing").

v1 pairing-scope decision (documented, pre-approved): `ModelResponse` carries
`model_snapshot` (SPEC_2 §7.2 amendment A-R1.9) but `provider` lives on the
paired `ModelRequest` event (same span_id, phase=START vs the response's
phase=END) — a separate event. Full request/response pairing against the
store (looking up an already-ingested ModelRequest for a ModelResponse
arriving in a later batch) is out of scope for this milestone slice. Cost is
only computed when the SAME BATCH also contains the paired ModelRequest
(same span_id), so provider is available without a store round-trip;
otherwise cost_usd is left unset rather than guessed. This is a v1
simplification — later milestones can do a store lookup for cross-batch
pairing.
"""

from __future__ import annotations

import datetime

from tracelens_core import cost as cost_mod
from tracelens_core.generated.tlp.v2 import tlp_pb2


def stamp_received_at(event: tlp_pb2.Event) -> str:
    """Returns an ISO8601 UTC string for the `received_at` storage column
    (TEXT per SPEC_4 §13.2 DDL). Does not mutate `event` itself — the proto
    Event has no received_at field (it's a storage-layer concept per the
    DDL), so callers pass this string straight to the store."""
    return datetime.datetime.now(datetime.UTC).isoformat()


def build_model_request_index(batch: list[tlp_pb2.Event]) -> dict[str, tlp_pb2.Event]:
    """span_id -> ModelRequest event, for every ModelRequest in this batch."""
    index: dict[str, tlp_pb2.Event] = {}
    for event in batch:
        if event.WhichOneof("body") == "model_request":
            index[event.span_id] = event
    return index


def compute_model_response_cost(
    event: tlp_pb2.Event,
    request_index: dict[str, tlp_pb2.Event],
) -> float | None:
    """Returns computed cost_usd for a ModelResponse event, or None if not
    computable (either because it's not a model_response, cost is already
    set, or the paired ModelRequest isn't in this batch -- see module doc).
    """
    if event.WhichOneof("body") != "model_response":
        return None

    response = event.model_response
    existing = response.result.metrics.cost_usd
    if existing:
        return None  # already has a nonzero cost; do not overwrite

    request_event = request_index.get(event.span_id)
    if request_event is None:
        return None  # paired ModelRequest not in this batch -- skip (v1 scope)

    provider = request_event.model_request.provider
    model_snapshot = response.model_snapshot
    if not provider or not model_snapshot:
        return None

    metrics = response.result.metrics
    return cost_mod.compute_cost(
        provider=provider,
        model_snapshot=model_snapshot,
        tokens_in=metrics.tokens_in,
        tokens_out=metrics.tokens_out,
        tokens_cached=metrics.tokens_cached,
    )
