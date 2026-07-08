"""Trace-only replay simulator. Spec: SPEC_5 §16.2 and §16.6."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any

from tracelens_core.cost import compute_cost
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid
from tracelens_core.values import build_value_sync
from tracelens_sandbox.contracts import BoundaryPolicyClass

from tracelens_server.finalize import finalize_trace
from tracelens_server.ingest.enrich import (
    build_model_request_index,
    compute_model_response_cost,
    stamp_received_at,
)
from tracelens_server.ingest.errors import TLP_4031, TLP_4093, TLP_4220, TLP_5000
from tracelens_server.ingest.validate import validate_event
from tracelens_server.replay.providers import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    MAX_PROVIDER_RETRIES,
    ProviderRegistry,
    ReplayModelRequest,
    ReplayModelResult,
    ReplayProviderCapabilityError,
    ReplayProviderError,
    budget_divergence,
    estimate_projected_cost_usd,
    execute_with_timeout,
    provider_error_divergence,
    should_retry_provider_error,
    sleep_before_retry,
    unsupported_boundary_divergence,
)
from tracelens_server.storage.extract import EnrichedEvent


@dataclass
class _ExecutedModelCall:
    provider: str
    model: str
    result: ReplayModelResult


@dataclass
class _ReplayExecution:
    calls_by_span: dict[str, _ExecutedModelCall]
    cost_usd: float = 0.0
    provider_calls: int = 0
    budget_projected_usd: float = 0.0
    divergences: list[dict[str, Any]] | None = None


class ReplayError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        *,
        divergences: list[dict[str, Any]] | None = None,
        provider_calls: int = 0,
        budget_projected_usd: float = 0.0,
        cost_usd: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.divergences = divergences or []
        self.provider_calls = provider_calls
        self.budget_projected_usd = budget_projected_usd
        self.cost_usd = cost_usd


async def run_trace_replay(
    *,
    store: Any,
    project: str,
    trace_id: str,
    overrides: dict[str, Any] | None,
    max_cost_usd: float = 5.0,
    mode: str = "trace",
    pubsub: Any = None,
    provider_registry: ProviderRegistry | None = None,
    provider_timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    overrides = overrides or {}
    if mode != "trace":
        raise ReplayError(TLP_4031, f"unsupported replay mode: {mode}", 403)

    trace = await store.get_trace(project, trace_id)
    events: list[tlp_pb2.Event] = trace["events"]
    if not events:
        raise ReplayError("TLP-4040", f"trace not found: {trace_id}", 404)

    summary = trace["summary"]
    if summary.get("score") is None:
        summary_row = await finalize_trace(store, project, trace_id)
        summary = summary_row.__dict__

    score = int(summary.get("score") or 0)
    band = summary.get("band") or "observe"
    if score == 0 or band == "observe":
        raise ReplayError(TLP_4031, f"trace {trace_id} is not replayable", 403)
    if score < 60 and overrides:
        raise ReplayError(
            TLP_4031,
            f"trace {trace_id} band {band!r} supports ledger-only replay, not overrides",
            403,
        )

    _validate_overrides(events, overrides)
    dirty_model_spans = _dirty_model_spans(events, overrides.get("model_calls"))

    replay_id = await store.create_replay_session(
        original_trace=trace_id,
        overrides=json.dumps(overrides, sort_keys=True),
        mode=mode,
    )
    result_trace = new_ulid()
    execution = _ReplayExecution(calls_by_span={}, divergences=[])
    try:
        execution = await _execute_dirty_model_calls(
            events=events,
            dirty_model_spans=dirty_model_spans,
            overrides=overrides,
            max_cost_usd=max_cost_usd,
            provider_registry=provider_registry or ProviderRegistry(),
            provider_timeout_seconds=provider_timeout_seconds,
        )
        replay_events = _build_replay_events(
            events, trace_id, result_trace, dirty_model_spans, overrides, execution.calls_by_span
        )
        await _ingest_replay_events(store, pubsub, project, replay_events)
        summary_row = await finalize_trace(store, project, result_trace)
        await store.finish_replay_session(
            replay_id=replay_id,
            status="complete",
            result_trace=result_trace,
            cost_usd=execution.cost_usd,
            divergences=execution.divergences,
            provider_calls=execution.provider_calls,
            budget_projected_usd=execution.budget_projected_usd,
        )
    except ReplayError as exc:
        await store.finish_replay_session(
            replay_id=replay_id,
            status="error",
            result_trace=None,
            cost_usd=exc.cost_usd,
            divergences=exc.divergences,
            error_code=exc.code,
            error_message=exc.message,
            provider_calls=exc.provider_calls,
            budget_projected_usd=exc.budget_projected_usd,
        )
        raise
    except Exception:
        await store.finish_replay_session(
            replay_id=replay_id,
            status="error",
            result_trace=None,
            cost_usd=execution.cost_usd,
            divergences=execution.divergences,
            error_code=TLP_5000,
            error_message="replay failed during ingest/finalization",
            provider_calls=execution.provider_calls,
            budget_projected_usd=execution.budget_projected_usd,
        )
        raise
    return {
        "id": replay_id,
        "original_trace": trace_id,
        "status": "complete",
        "result_trace": result_trace,
        "cost_usd": execution.cost_usd,
        "summary": summary_row.__dict__,
        "divergences": execution.divergences,
        "provider_calls": execution.provider_calls,
        "budget_projected_usd": execution.budget_projected_usd,
    }


def _validate_overrides(events: list[tlp_pb2.Event], overrides: dict[str, Any]) -> None:
    span_ids = {event.span_id for event in events}
    boundary_ids: set[str] = set()
    for event in events:
        body_case = event.WhichOneof("body")
        if body_case is None:
            continue
        call = getattr(getattr(event, body_case), "call", None)
        if call is not None and call.boundary_id:
            boundary_ids.add(call.boundary_id)

    for category, value in overrides.items():
        if category == "memory":
            continue
        if not isinstance(value, dict):
            continue
        for target in value:
            if target == "*":
                continue
            if target not in span_ids and target not in boundary_ids:
                raise ReplayError(
                    TLP_4220,
                    f"override {category}.{target} references unknown span/boundary",
                    422,
                )


def _dirty_model_spans(events: list[tlp_pb2.Event], model_overrides: object) -> set[str]:
    if not isinstance(model_overrides, dict) or not model_overrides:
        return set()
    model_spans = {
        event.span_id
        for event in events
        if _boundary_policy_class(event) == BoundaryPolicyClass.MODEL
    }
    if "*" in model_overrides:
        return model_spans
    dirty: set[str] = set()
    for event in events:
        if event.WhichOneof("body") != "model_request":
            continue
        boundary_id = event.model_request.call.boundary_id
        if event.span_id in model_overrides or boundary_id in model_overrides:
            dirty.add(event.span_id)
    return dirty


def _boundary_policy_class(event: tlp_pb2.Event) -> BoundaryPolicyClass:
    if event.WhichOneof("body") in {"model_request", "model_response"}:
        return BoundaryPolicyClass.MODEL
    if event.effect in {tlp_pb2.PURE, tlp_pb2.READ}:
        return BoundaryPolicyClass.PURE_READ
    return BoundaryPolicyClass.WRITE_EXTERNAL


async def _execute_dirty_model_calls(
    *,
    events: list[tlp_pb2.Event],
    dirty_model_spans: set[str],
    overrides: dict[str, Any],
    max_cost_usd: float,
    provider_registry: ProviderRegistry,
    provider_timeout_seconds: float,
) -> _ReplayExecution:
    execution = _ReplayExecution(calls_by_span={}, divergences=[])
    if not dirty_model_spans:
        return execution

    requests = {
        event.span_id: event for event in events if event.WhichOneof("body") == "model_request"
    }
    responses = {
        event.span_id: event for event in events if event.WhichOneof("body") == "model_response"
    }
    for span_id in sorted(dirty_model_spans, key=lambda span: _span_order(events, span)):
        request_event = requests.get(span_id)
        if request_event is None:
            response_event = responses.get(span_id)
            divergence = unsupported_boundary_divergence(
                source_span=span_id,
                boundary_id=_response_boundary_id(response_event),
                detail="hosted replay requires a recorded model_request for the dirty span",
            )
            raise ReplayError(
                TLP_4031,
                "model replay span is missing its recorded request",
                403,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=execution.budget_projected_usd,
                cost_usd=execution.cost_usd,
            )

        response_event = responses.get(span_id)
        override = _model_override_for(
            span_id, request_event.model_request.call.boundary_id, overrides.get("model_calls")
        )
        provider = str(override.get("provider") or "fake")
        model = str(
            override.get("model")
            or request_event.model_request.model_alias
            or (response_event.model_response.model_snapshot if response_event is not None else "")
            or "fake-model"
        )
        try:
            request_payload = _request_payload_for_provider(
                request_event=request_event,
                provider=provider,
                span_id=span_id,
            )
        except ReplayError as exc:
            _attach_execution_metadata(exc, execution)
            raise
        max_tokens = _max_tokens(override, request_payload)
        replay_request = ReplayModelRequest(
            provider=provider,
            model=model,
            request=request_payload,
            max_tokens=max_tokens,
            source_span=span_id,
            boundary_id=request_event.model_request.call.boundary_id,
        )
        try:
            client = provider_registry.client_for(provider)
        except ReplayProviderCapabilityError as exc:
            divergence = unsupported_boundary_divergence(
                source_span=span_id,
                boundary_id=replay_request.boundary_id,
                detail=str(exc),
            )
            raise ReplayError(
                TLP_4031,
                str(exc),
                403,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=execution.budget_projected_usd,
                cost_usd=execution.cost_usd,
            ) from exc
        try:
            result = await _execute_provider_call(
                client=client,
                request=replay_request,
                source_response=response_event,
                execution=execution,
                max_cost_usd=max_cost_usd,
                provider_timeout_seconds=provider_timeout_seconds,
            )
        except ReplayProviderError as exc:
            divergence = provider_error_divergence(
                request=replay_request,
                error=exc,
                retry_index=0,
            )
            raise ReplayError(
                TLP_5000,
                "provider replay failed",
                500,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=execution.budget_projected_usd,
                cost_usd=execution.cost_usd,
            ) from exc
        execution.calls_by_span[span_id] = _ExecutedModelCall(
            provider=provider,
            model=model,
            result=result,
        )
    return execution


async def _execute_provider_call(
    *,
    client: Any,
    request: ReplayModelRequest,
    source_response: tlp_pb2.Event | None,
    execution: _ReplayExecution,
    max_cost_usd: float,
    provider_timeout_seconds: float,
) -> ReplayModelResult:
    tokens_in = _estimate_tokens_in(request, source_response)
    last_error: ReplayProviderError | None = None
    for retry_index in range(MAX_PROVIDER_RETRIES + 1):
        projected = estimate_projected_cost_usd(
            provider=request.provider,
            model=request.model,
            tokens_in=tokens_in,
            max_tokens=request.max_tokens,
        )
        if execution.cost_usd + execution.budget_projected_usd + projected > max_cost_usd:
            projected_total = execution.cost_usd + execution.budget_projected_usd + projected
            divergence = budget_divergence(
                request=request,
                projected_cost_usd=projected_total,
                max_cost_usd=max_cost_usd,
            )
            raise ReplayError(
                TLP_4093,
                (
                    "replay budget exceeded: projected "
                    f"${divergence['projected_cost_usd']:.6f} > ${max_cost_usd:.6f}"
                ),
                409,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=projected_total,
                cost_usd=execution.cost_usd,
            )
        # Reserve projected budget for each attempt before calling the provider.
        # Failed/timeout attempts keep their reservation because the worker thread
        # may continue and the provider may still bill; successful attempts release
        # the reservation and replace it with measured/estimated actual cost.
        execution.budget_projected_usd += projected
        execution.provider_calls += 1
        try:
            result = await execute_with_timeout(
                client,
                request,
                timeout_seconds=provider_timeout_seconds,
            )
        except ReplayProviderCapabilityError as exc:
            divergence = unsupported_boundary_divergence(
                source_span=request.source_span,
                boundary_id=request.boundary_id,
                detail=str(exc),
            )
            raise ReplayError(
                TLP_4031,
                str(exc),
                403,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=execution.budget_projected_usd,
                cost_usd=execution.cost_usd,
            ) from exc
        except ReplayProviderError as exc:
            last_error = exc
            if retry_index < MAX_PROVIDER_RETRIES and should_retry_provider_error(exc):
                await sleep_before_retry(retry_index)
                continue
            divergence = provider_error_divergence(
                request=request,
                error=exc,
                retry_index=retry_index,
            )
            raise ReplayError(
                TLP_5000,
                "provider replay failed",
                500,
                divergences=[divergence],
                provider_calls=execution.provider_calls,
                budget_projected_usd=execution.budget_projected_usd,
                cost_usd=execution.cost_usd,
            ) from exc

        actual_cost = _actual_cost_usd(request, result, projected)
        execution.budget_projected_usd = max(0.0, execution.budget_projected_usd - projected)
        execution.cost_usd += actual_cost
        return replace(result, cost_usd=actual_cost)

    assert last_error is not None
    raise last_error


def _attach_execution_metadata(exc: ReplayError, execution: _ReplayExecution) -> None:
    exc.provider_calls = execution.provider_calls
    exc.budget_projected_usd = execution.budget_projected_usd
    exc.cost_usd = execution.cost_usd


def _span_order(events: list[tlp_pb2.Event], span_id: str) -> int:
    for index, event in enumerate(events):
        if event.span_id == span_id:
            return index
    return len(events)


def _response_boundary_id(event: tlp_pb2.Event | None) -> str:
    if event is None:
        return ""
    return event.span_id


def _model_override_for(span_id: str, boundary_id: str, model_overrides: object) -> dict[str, Any]:
    if not isinstance(model_overrides, dict):
        return {}
    override: dict[str, Any] = {}
    for key in ("*", boundary_id, span_id):
        item = model_overrides.get(key)
        if isinstance(item, dict):
            override.update(item)
    return override


def _request_payload_for_provider(
    *,
    request_event: tlp_pb2.Event,
    provider: str,
    span_id: str,
) -> dict[str, Any]:
    value = request_event.model_request.call.input
    if value.WhichOneof("repr") != "inline":
        if provider == "fake":
            return {}
        divergence = unsupported_boundary_divergence(
            source_span=span_id,
            boundary_id=request_event.model_request.call.boundary_id,
            detail="hosted replay cannot synthesize a request from non-inline recorded content",
        )
        raise ReplayError(
            TLP_4031,
            "hosted replay requires inline recorded model request content",
            403,
            divergences=[divergence],
        )
    try:
        payload = json.loads(value.inline.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        if provider == "fake":
            return {}
        divergence = unsupported_boundary_divergence(
            source_span=span_id,
            boundary_id=request_event.model_request.call.boundary_id,
            detail="hosted replay cannot synthesize a request from non-JSON recorded content",
        )
        raise ReplayError(
            TLP_4031,
            "hosted replay requires JSON recorded model request content",
            403,
            divergences=[divergence],
        ) from exc
    return payload if isinstance(payload, dict) else {}


def _max_tokens(override: dict[str, Any], request_payload: dict[str, Any]) -> int:
    value = override.get("max_tokens")
    if value is None:
        value = request_payload.get("max_tokens", request_payload.get("max_completion_tokens"))
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return DEFAULT_MAX_TOKENS
    return parsed if parsed > 0 else DEFAULT_MAX_TOKENS


def _estimate_tokens_in(
    request: ReplayModelRequest,
    source_response: tlp_pb2.Event | None,
) -> int:
    if source_response is not None:
        tokens = source_response.model_response.result.metrics.tokens_in
        if tokens:
            return int(tokens)
    return max(1, len(json.dumps(request.request, sort_keys=True)) // 4)


def _actual_cost_usd(
    request: ReplayModelRequest,
    result: ReplayModelResult,
    projected_cost_usd: float,
) -> float:
    if result.cost_usd > 0:
        return result.cost_usd
    computed = compute_cost(
        request.provider,
        request.model,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
    )
    return computed if computed is not None else projected_cost_usd


def _build_replay_events(
    events: list[tlp_pb2.Event],
    original_trace: str,
    result_trace: str,
    dirty_model_spans: set[str],
    overrides: dict[str, Any],
    calls_by_span: dict[str, _ExecutedModelCall],
) -> list[tlp_pb2.Event]:
    replay_events: list[tlp_pb2.Event] = []
    for source in events:
        event = deepcopy(source)
        event.event_id = new_ulid()
        event.trace_id = result_trace
        event.replay.replay_of = original_trace
        event.replay.source_span = source.span_id
        event.replay.served_from_ledger = source.span_id not in dirty_model_spans

        if source.span_id in dirty_model_spans:
            body_case = event.WhichOneof("body")
            if body_case in {"model_request", "model_response"}:
                event.attributes["new_sample"].b = True
                event.replay.served_from_ledger = False
                _apply_model_override(event, overrides.get("model_calls", {}), calls_by_span)

        replay_events.append(event)
    return replay_events


def _apply_model_override(
    event: tlp_pb2.Event,
    model_overrides: object,
    calls_by_span: dict[str, _ExecutedModelCall],
) -> None:
    override = _model_override_for(
        event.replay.source_span,
        event.model_request.call.boundary_id if event.WhichOneof("body") == "model_request" else "",
        model_overrides,
    )
    executed = calls_by_span.get(event.replay.source_span)

    if event.WhichOneof("body") == "model_request":
        if executed is not None:
            event.model_request.provider = executed.provider
            event.model_request.model_alias = executed.model
        else:
            if "model" in override:
                event.model_request.model_alias = str(override["model"])
            if "provider" in override:
                event.model_request.provider = str(override["provider"])
    elif event.WhichOneof("body") == "model_response":
        if executed is None:
            raise RuntimeError(
                f"dirty model response {event.replay.source_span!r} missing provider execution"
            )
        result = executed.result
        event.model_response.result.output.CopyFrom(
            build_value_sync(result.output, "application/json")
        )
        event.model_response.result.metrics.cost_usd = result.cost_usd
        event.model_response.result.metrics.tokens_in = result.tokens_in
        event.model_response.result.metrics.tokens_out = result.tokens_out
        event.model_response.model_snapshot = result.model_snapshot or executed.model
        event.model_response.finish_reason = result.finish_reason
        event.model_response.provider_response_id = result.provider_response_id


async def _ingest_replay_events(
    store: Any, pubsub: Any, project: str, events: list[tlp_pb2.Event]
) -> None:
    for event in events:
        validate_event(event)
    request_index = build_model_request_index(events)
    enriched = [
        EnrichedEvent(
            event=event,
            received_at=stamp_received_at(event),
            cost_usd_override=compute_model_response_cost(event, request_index),
        )
        for event in events
    ]
    await store.insert_events(enriched)
    if pubsub is not None:
        from google.protobuf.json_format import MessageToDict

        for event in events:
            pubsub.publish_event(project, MessageToDict(event, preserving_proto_field_name=True))
