"""S2.1/S2.2 freeze and trace-only replay product tests."""

from __future__ import annotations

import asyncio
import datetime
import gzip
import json
import logging
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.values import build_value_sync
from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import (
    BundleExpiredError,
    BundleIntegrityError,
    BundleReader,
    BundleSignatureError,
)
from tracelens_server.app import create_app
from tracelens_server.replay import simulator
from tracelens_server.replay.providers import (
    AnthropicReplayProvider,
    OpenAIReplayProvider,
    ProviderRegistry,
    ReplayModelRequest,
    ReplayModelResult,
    ReplayProviderError,
    ReplayProviderTimeout,
    execute_with_timeout,
    load_provider_secrets,
)

from .helpers import make_event


@pytest.fixture
def client(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "tracelens.db"),
        blob_root=str(tmp_path / "blobs"),
        bundle_root=str(tmp_path / "bundles"),
        sweep_interval_s=3600.0,
    )
    with TestClient(app) as c:
        yield c


def _post_events(client: TestClient, events: list[tlp_pb2.Event]) -> None:
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200, resp.text


async def _put_blob(store, digest: bytes, data: bytes) -> None:
    async def _chunks():
        yield data

    await store.put(digest, _chunks())


def _checkpoint_json(checkpoint_id: str = "ckpt-s2") -> tuple[str, bytes]:
    checkpoint = tlp_pb2.Checkpoint(
        checkpoint_id=checkpoint_id,
        kind=tlp_pb2.Checkpoint.WORKFLOW_START,
    )
    checkpoint.env.runtime.os = "test"
    checkpoint.env.runtime.arch = "unit"
    checkpoint.env.runtime.runtime_version = "python"
    data = MessageToDict(checkpoint, preserving_proto_field_name=True)
    encoded = canonical.canonicalize(data)
    return encoded.decode("utf-8"), canonical.digest(encoded)


def test_replay_simulator_uses_boundary_policy_classification():
    model_event = make_event(body_type="model_request", effect=tlp_pb2.EXTERNAL)
    pure_event = make_event(body_type="log", effect=tlp_pb2.PURE)
    read_event = make_event(body_type="log", effect=tlp_pb2.READ)
    write_event = make_event(body_type="log", effect=tlp_pb2.WRITE)

    assert simulator._boundary_policy_class(model_event) == contracts.BoundaryPolicyClass.MODEL
    assert simulator._boundary_policy_class(pure_event) == contracts.BoundaryPolicyClass.PURE_READ
    assert simulator._boundary_policy_class(read_event) == contracts.BoundaryPolicyClass.PURE_READ
    assert (
        simulator._boundary_policy_class(write_event)
        == contracts.BoundaryPolicyClass.WRITE_EXTERNAL
    )


def _sound_trace(trace_id: str = "trc-s2", project_id: str = "proj-1") -> list[tlp_pb2.Event]:
    checkpoint_json, checkpoint_digest = _checkpoint_json()
    model_span = "span-model-s2"
    events = [
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-ckpt-s2",
            lamport=1,
            seq=1,
            body_type="checkpoint",
            checkpoint_id="ckpt-s2",
            checkpoint_json=checkpoint_json,
            cas_digest=checkpoint_digest,
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-workflow-s2",
            lamport=2,
            seq=2,
            body_type="workflow_start",
            start_checkpoint_id="ckpt-s2",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=3,
            seq=3,
            body_type="model_request",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id=model_span,
            lamport=4,
            seq=4,
            body_type="model_response",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.EXTERNAL,
        ),
        make_event(
            project_id=project_id,
            trace_id=trace_id,
            span_id="span-workflow-s2",
            lamport=5,
            seq=5,
            body_type="workflow_end",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
    ]
    events[2].model_request.call.input.CopyFrom(
        build_value_sync({"prompt": "email user@example.com"}, "application/json")
    )
    events[3].model_response.result.output.CopyFrom(
        build_value_sync({"content": "original"}, "application/json")
    )
    return events


def test_freeze_refuses_observe_trace_with_4031(client):
    events = _sound_trace("trc-observe-freeze")
    for event in events:
        event.capture_mode = tlp_pb2.OBSERVE
    _post_events(client, events)

    resp = client.post(
        "/api/v2/projects/proj-1/traces/trc-observe-freeze/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "TLP-4031"


def test_freeze_missing_checkpoint_body_names_digest(client):
    trace_id = "trc-missing-checkpoint"
    missing = bytes.fromhex("12" * 32)
    events = [
        make_event(
            trace_id=trace_id,
            lamport=1,
            body_type="workflow_start",
            start_checkpoint_id="ckpt-missing",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            trace_id=trace_id,
            lamport=2,
            body_type="checkpoint",
            checkpoint_id="ckpt-missing",
            cas_digest=missing,
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
        make_event(
            trace_id=trace_id,
            lamport=3,
            body_type="workflow_end",
            determinism=tlp_pb2.DETERMINISTIC,
            effect=tlp_pb2.PURE,
        ),
    ]
    _post_events(client, events)

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "TLP-4005"
    assert missing.hex() in resp.json()["error"]["message"]


def test_strict_freeze_sets_non_matchable_and_redacts_values(client):
    trace_id = "trc-strict-freeze"
    original_digest = _sound_trace(trace_id)[2].model_request.call.input.digest
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "strict"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert reader.manifest.matchable is False
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    value = request.model_request.call.input
    assert value.digest == original_digest
    assert value.redactions[0].detector == "strict"
    assert json.loads(value.inline.decode("utf-8"))["__digest__"] == original_digest.hex()


def test_standard_freeze_is_matchable_and_redacts_inline_pii(client):
    trace_id = "trc-standard-freeze"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert reader.manifest.matchable is True
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    payload = json.loads(request.model_request.call.input.inline.decode("utf-8"))
    assert payload["prompt"] == "email <redacted:email>"
    assert request.model_request.call.input.redactions[0].detector == "email"


def test_standard_freeze_strips_blob_backed_content(client):
    trace_id = "trc-standard-blob-freeze"
    blob = ("contact user@example.com\n" * 400).encode("utf-8")
    digest = canonical.digest(blob)
    asyncio.run(_put_blob(client.app.state.blob_store, digest, blob))
    events = _sound_trace(trace_id)
    events[2].model_request.call.input.CopyFrom(
        tlp_pb2.Value(
            media_type="text/plain",
            digest=digest,
            size_bytes=len(blob),
            blob=tlp_pb2.BlobRef(
                digest=digest,
                size_bytes=len(blob),
                preview="contact user@example.com",
            ),
        )
    )
    _post_events(client, events)

    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard"},
    )

    assert resp.status_code == 200, resp.text
    bundle_id = resp.json()["data"]["bundle_id"]
    with BundleReader(client.app.state.bundle_root + f"/{bundle_id}.esb") as reader:
        assert not any(name.startswith("blobs/") for name in reader.manifest.content_index)
        events = reader.read_events()
    request = next(event for event in events if event.WhichOneof("body") == "model_request")
    value = request.model_request.call.input
    assert value.digest == digest
    assert value.WhichOneof("repr") == "inline"
    assert value.redactions[0].detector == "standard_blob"
    assert "user@example.com" not in value.inline.decode("utf-8")


def test_bundle_reader_rejects_expired_tampered_and_unsigned(client, tmp_path):
    trace_id = "trc-bundle-verify"
    _post_events(client, _sound_trace(trace_id))
    resp = client.post(
        f"/api/v2/projects/proj-1/traces/{trace_id}/freeze",
        json={"redaction_profile": "standard", "ttl_days": 1},
    )
    assert resp.status_code == 200, resp.text
    path = client.app.state.bundle_root + f"/{resp.json()['data']['bundle_id']}.esb"

    with pytest.raises(BundleExpiredError):
        BundleReader(path, now=datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=2))

    tampered = tmp_path / "tampered.esb"
    with zipfile.ZipFile(path, mode="r") as source:
        with zipfile.ZipFile(tampered, mode="w", compression=zipfile.ZIP_STORED) as dest:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == contracts.ESB_EVENTS:
                    data = b"tampered"
                dest.writestr(info, data)
    with pytest.raises(BundleIntegrityError):
        BundleReader(tampered)

    unsigned = tmp_path / "unsigned.esb"
    manifest = tlp_pb2.BundleManifest(
        bundle_version=contracts.ESB_VERSION,
        trace_id="trc-unsigned",
        source_project="proj-1",
        matchable=True,
    )
    manifest_json = MessageToDict(manifest, preserving_proto_field_name=True)
    with zipfile.ZipFile(unsigned, mode="w") as zf:
        zf.writestr(contracts.ESB_MANIFEST, canonical.canonicalize(manifest_json))
    with pytest.raises(BundleSignatureError):
        BundleReader(unsigned)


def test_replay_trace_is_ingested_finalized_and_queryable(client):
    trace_id = "trc-replay-source"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {}, "max_cost_usd": 5.0},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    result_trace = data["result_trace"]
    detail = client.get(f"/api/v2/projects/proj-1/traces/{result_trace}")
    assert detail.status_code == 200
    summary = detail.json()["data"]["summary"]
    assert summary["replay_of"] == trace_id
    assert isinstance(summary["score"], int)
    events = detail.json()["data"]["events"]
    assert all(event["replay"]["served_from_ledger"] for event in events)


def test_bundle_and_replay_routes_are_project_scoped(client):
    trace_id = "trc-project-scoped"
    _post_events(client, _sound_trace(trace_id))

    freeze = client.post(f"/api/v2/projects/proj-1/traces/{trace_id}/freeze")
    assert freeze.status_code == 200, freeze.text
    bundle_id = freeze.json()["data"]["bundle_id"]
    replay = client.post("/api/v2/projects/proj-1/replays", json={"trace_id": trace_id})
    assert replay.status_code == 200, replay.text
    replay_id = replay.json()["data"]["id"]

    assert client.get(f"/api/v2/projects/proj-2/bundles/{bundle_id}").status_code == 404
    assert client.get(f"/api/v2/projects/proj-2/bundles/{bundle_id}/download").status_code == 404
    assert client.get("/api/v2/projects/proj-2/bundles").json()["data"] == []
    assert client.get(f"/api/v2/projects/proj-2/replays/{replay_id}").status_code == 404
    assert client.get("/api/v2/projects/proj-2/replays").json()["data"] == []


def test_model_override_marks_new_sample(client):
    trace_id = "trc-new-sample"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 5.0,
        },
    )

    assert resp.status_code == 200, resp.text
    result_trace = resp.json()["data"]["result_trace"]
    detail = client.get(f"/api/v2/projects/proj-1/traces/{result_trace}")
    events = detail.json()["data"]["events"]
    model_events = [
        event for event in events if "model_request" in event or "model_response" in event
    ]
    assert model_events
    assert all(event["attributes"]["new_sample"]["b"] for event in model_events)
    assert all(event["replay"]["served_from_ledger"] is False for event in model_events)


def test_replay_budget_mode_memory_and_partial_band_gates(client):
    trace_id = "trc-replay-gates"
    _post_events(client, _sound_trace(trace_id))

    budget = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 0,
        },
    )
    assert budget.status_code == 409
    assert budget.json()["error"]["code"] == "TLP-4093"
    rows = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"]
    assert rows[0]["status"] == "error"
    assert rows[0]["error_code"] == "TLP-4093"
    assert rows[0]["provider_calls"] == 0
    assert rows[0]["divergences"][0]["kind"] == "budget_exceeded"

    mode = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "mode": "full"},
    )
    assert mode.status_code == 403
    assert mode.json()["error"]["code"] == "TLP-4031"

    memory = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {"memory": {"store:key": {"value": 1}}}},
    )
    assert memory.status_code == 200, memory.text

    partial_trace = "trc-partial-override"
    partial_events = _sound_trace(partial_trace)
    partial_events[1].workflow_start.start_checkpoint_id = ""
    partial_events[2].model_request.call.input.capture_incomplete = True
    _post_events(client, partial_events)
    partial = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": partial_trace,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
        },
    )
    assert partial.status_code == 403
    assert partial.json()["error"]["code"] == "TLP-4031"


def test_replay_session_is_marked_error_if_ingest_fails(client, monkeypatch):
    trace_id = "trc-replay-error"
    _post_events(client, _sound_trace(trace_id))

    async def fail_insert(_events):
        raise RuntimeError("boom")

    monkeypatch.setattr(client.app.state.store, "insert_events", fail_insert)

    with pytest.raises(RuntimeError, match="boom"):
        client.post("/api/v2/projects/proj-1/replays", json={"trace_id": trace_id})

    rows = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"]
    assert rows[0]["status"] == "error"
    assert rows[0]["result_trace"] is None


def test_replay_unknown_override_returns_4220(client):
    trace_id = "trc-unknown-override"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={"trace_id": trace_id, "overrides": {"model_calls": {"missing-span": {}}}},
    )

    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "TLP-4220"


class _CountingProvider:
    def __init__(
        self,
        *,
        result: ReplayModelResult | None = None,
        failures: list[ReplayProviderError] | None = None,
    ) -> None:
        self.calls = 0
        self.result = result or ReplayModelResult(
            output={"content": "hosted"},
            model_snapshot="unknown-hosted-model",
            tokens_in=12,
            tokens_out=8,
            cost_usd=0.0001,
        )
        self.failures = list(failures or [])

    async def execute(self, _request: ReplayModelRequest) -> ReplayModelResult:
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return self.result


def _install_registry(monkeypatch, provider_name: str, provider: _CountingProvider) -> None:
    monkeypatch.setattr(
        simulator,
        "ProviderRegistry",
        lambda: ProviderRegistry(clients={provider_name: provider}),
    )


def test_unknown_price_model_small_budget_never_calls_provider(client, monkeypatch):
    trace_id = "trc-unknown-price-budget"
    _post_events(client, _sound_trace(trace_id))
    provider = _CountingProvider()
    _install_registry(monkeypatch, "openai", provider)

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {
                "model_calls": {
                    "span-model-s2": {"provider": "openai", "model": "unknown-price-model"}
                }
            },
            "max_cost_usd": 0.000001,
        },
    )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "TLP-4093"
    assert provider.calls == 0
    row = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"][0]
    assert row["divergences"][0]["kind"] == "budget_exceeded"


def test_replay_rechecks_budget_before_retry_and_persists_divergence(client, monkeypatch):
    trace_id = "trc-budget-before-retry"
    _post_events(client, _sound_trace(trace_id))
    provider = _CountingProvider(
        failures=[ReplayProviderError("rate limited", retryable=True, http_status=429)]
    )
    _install_registry(monkeypatch, "openai", provider)

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {
                "model_calls": {
                    "span-model-s2": {"provider": "openai", "model": "unknown-price-model"}
                }
            },
            "max_cost_usd": 0.5,
        },
    )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "TLP-4093"
    assert provider.calls == 1
    row = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"][0]
    assert row["provider_calls"] == 1
    assert row["divergences"][0]["kind"] == "budget_exceeded"


def test_retry_behavior_is_capped_and_success_records_provider_counts(client, monkeypatch):
    trace_id = "trc-provider-retry-success"
    _post_events(client, _sound_trace(trace_id))
    provider = _CountingProvider(
        failures=[
            ReplayProviderError("busy", retryable=True, http_status=500),
            ReplayProviderError("busy", retryable=True, http_status=500),
        ]
    )
    _install_registry(monkeypatch, "openai", provider)

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {
                "model_calls": {
                    "span-model-s2": {"provider": "openai", "model": "unknown-price-model"}
                }
            },
            "max_cost_usd": 5.0,
        },
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert provider.calls == 3
    assert data["provider_calls"] == 3
    assert 0.8 < data["budget_projected_usd"] < 0.9
    assert data["divergences"] == []


def test_provider_capability_errors_are_user_facing_4031(client, monkeypatch):
    trace_id = "trc-provider-not-configured"
    _post_events(client, _sound_trace(trace_id))
    monkeypatch.setattr(simulator, "ProviderRegistry", lambda: ProviderRegistry(clients={}))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {
                "model_calls": {"span-model-s2": {"provider": "openai", "model": "gpt-test"}}
            },
            "max_cost_usd": 5.0,
        },
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "TLP-4031"
    row = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"][0]
    assert row["error_code"] == "TLP-4031"
    assert row["divergences"][0]["kind"] == "unsupported_boundary"


def test_provider_timeout_and_non_retryable_errors_persist_provider_error(client, monkeypatch):
    trace_id = "trc-provider-error"
    _post_events(client, _sound_trace(trace_id))
    provider = _CountingProvider(
        failures=[ReplayProviderError("bad request", retryable=False, http_status=400)]
    )
    _install_registry(monkeypatch, "openai", provider)

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {
                "model_calls": {
                    "span-model-s2": {"provider": "openai", "model": "unknown-price-model"}
                }
            },
            "max_cost_usd": 5.0,
        },
    )

    assert resp.status_code == 500
    assert provider.calls == 1
    row = client.get(f"/api/v2/projects/proj-1/replays?trace_id={trace_id}").json()["data"][0]
    assert row["error_code"] == "TLP-5000"
    assert row["provider_calls"] == 1
    assert row["divergences"][0]["kind"] == "provider_error"


def test_diff_report_includes_persisted_replay_divergences(client):
    trace_id = "trc-diff-replay-divergence"
    _post_events(client, _sound_trace(trace_id))

    failed = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 0,
        },
    )
    assert failed.status_code == 409
    replay = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
            "max_cost_usd": 5,
        },
    )
    assert replay.status_code == 200, replay.text
    replay_id = replay.json()["data"]["id"]
    asyncio.run(
        client.app.state.store.finish_replay_session(
            replay_id=replay_id,
            status="complete",
            result_trace=replay.json()["data"]["result_trace"],
            cost_usd=replay.json()["data"]["cost_usd"],
            divergences=[{"kind": "provider_error", "source_span": "span-model-s2"}],
            provider_calls=1,
            budget_projected_usd=0.001,
        )
    )

    diff = client.post(
        "/api/v2/projects/proj-1/diff",
        json={"trace_a": trace_id, "trace_b": replay.json()["data"]["result_trace"]},
    )

    assert diff.status_code == 200, diff.text
    divergences = diff.json()["data"]["divergences"]
    assert divergences[0]["kind"] == "provider_error"
    assert divergences[0]["replay_id"] == replay_id
    assert divergences[0]["trace_side"] == "b"


def test_secrets_loader_hygiene(tmp_path, monkeypatch, caplog):
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('[providers.openai]\napi_key = "sk-test-secret"\n', encoding="utf-8")
    if sys.platform != "win32":
        secrets.chmod(0o600)
    assert load_provider_secrets(secrets)["openai"]["api_key"] == "sk-test-secret"

    symlink = tmp_path / "link.toml"
    symlink.symlink_to(secrets)
    with pytest.raises(ReplayProviderError, match="symlink"):
        load_provider_secrets(symlink)

    dangling = tmp_path / "dangling.toml"
    dangling.symlink_to(tmp_path / "missing.toml")
    with pytest.raises(ReplayProviderError, match="symlink"):
        load_provider_secrets(dangling)

    if sys.platform != "win32":
        secrets.chmod(0o644)
        with pytest.raises(ReplayProviderError, match="0600"):
            load_provider_secrets(secrets)

    caplog.set_level(logging.WARNING)
    monkeypatch.setattr("tracelens_server.replay.providers.sys.platform", "win32")
    assert load_provider_secrets(secrets)["openai"]["api_key"] == "sk-test-secret"
    assert "skipping POSIX mode check" in caplog.text


def test_execute_with_timeout_does_not_hang():
    class SlowProvider:
        async def execute(self, _request: ReplayModelRequest) -> ReplayModelResult:
            await asyncio.sleep(1)
            return ReplayModelResult(output={}, model_snapshot="fake")

    request = ReplayModelRequest(
        provider="fake",
        model="fake",
        request={},
        max_tokens=1,
        source_span="span-timeout",
        boundary_id="model:fake",
    )
    with pytest.raises(ReplayProviderTimeout):
        asyncio.run(execute_with_timeout(SlowProvider(), request, timeout_seconds=0.01))


def test_fake_provider_replay_is_deterministic_queryable_and_does_not_leak_secret(client):
    trace_id = "trc-fake-deterministic"
    _post_events(client, _sound_trace(trace_id))

    resp = client.post(
        "/api/v2/projects/proj-1/replays",
        json={
            "trace_id": trace_id,
            "overrides": {"model_calls": {"span-model-s2": {"model": "fake-new"}}},
        },
    )

    assert resp.status_code == 200, resp.text
    assert "sk-test-secret" not in json.dumps(resp.json())
    result_trace = resp.json()["data"]["result_trace"]
    detail = client.get(f"/api/v2/projects/proj-1/traces/{result_trace}")
    assert detail.status_code == 200
    assert "sk-test-secret" not in json.dumps(detail.json())
    assert resp.json()["data"]["budget_projected_usd"] == 0
    model_events = [
        event
        for event in detail.json()["data"]["events"]
        if "model_request" in event or "model_response" in event
    ]
    assert all(event["attributes"]["new_sample"]["b"] for event in model_events)


def test_openai_and_anthropic_fake_clients_map_responses():
    class OpenAIClient:
        def __init__(self, api_key: str) -> None:
            assert api_key == "sk-openai"
            self.chat = self
            self.completions = self

        def create(self, **_payload):
            assert "stream" not in _payload
            assert "stream_options" not in _payload
            assert "max_tokens" not in _payload
            assert _payload["max_completion_tokens"] == 8
            return {
                "id": "chatcmpl-test",
                "model": "gpt-test",
                "choices": [
                    {"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
            }

    class AnthropicClient:
        def __init__(self, api_key: str) -> None:
            assert api_key == "sk-anthropic"
            self.messages = self

        def create(self, **_payload):
            assert "stream" not in _payload
            return {
                "id": "msg-test",
                "model": "claude-test",
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 11, "output_tokens": 5},
            }

    request = ReplayModelRequest(
        provider="openai",
        model="gpt-test",
        request={
            "messages": [{"role": "user", "content": "hi"}],
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": 8,
        },
        max_tokens=8,
        source_span="span-sdk",
        boundary_id="model:openai.chat",
    )

    openai_result = asyncio.run(
        OpenAIReplayProvider(api_key="sk-openai", client_factory=OpenAIClient).execute(request)
    )
    anthropic_result = asyncio.run(
        AnthropicReplayProvider(api_key="sk-anthropic", client_factory=AnthropicClient).execute(
            request
        )
    )

    assert openai_result.provider_response_id == "chatcmpl-test"
    assert openai_result.tokens_in == 7
    assert anthropic_result.provider_response_id == "msg-test"
    assert anthropic_result.tokens_out == 5
