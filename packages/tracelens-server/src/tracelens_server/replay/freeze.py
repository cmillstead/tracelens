"""Freeze traces into signed Execution Snapshot Bundles. Spec: SPEC_5 §15."""

from __future__ import annotations

import datetime
import json
from collections.abc import AsyncIterator
from copy import deepcopy
from pathlib import Path
from typing import Any

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import Message
from tracelens_core import canonical, redaction
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid
from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import BundleWriter
from tracelens_sandbox.ledger import ReplayLedger

from tracelens_server.finalize import finalize_trace
from tracelens_server.ingest.errors import TLP_4005, TLP_4031


class FreezeError(Exception):
    def __init__(self, code: str, message: str, http_status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


async def freeze_trace(
    *,
    store: Any,
    blob_store: Any,
    project: str,
    trace_id: str,
    bundle_root: str | Path,
    redaction_profile: str = "standard",
    ttl_days: int | None = None,
) -> dict[str, Any]:
    if (
        not isinstance(redaction_profile, str)
        or redaction_profile not in contracts.REDACTION_PROFILES
    ):
        raise FreezeError(TLP_4005, f"unknown redaction profile: {redaction_profile}", 400)
    if ttl_days is not None and (not isinstance(ttl_days, int) or ttl_days < 1):
        raise FreezeError(TLP_4005, f"invalid ttl_days: {ttl_days}", 400)

    trace = await store.get_trace(project, trace_id)
    if not trace["events"]:
        raise FreezeError("TLP-4040", f"trace not found: {trace_id}", 404)

    summary = trace["summary"]
    if summary.get("score") is None:
        summary_row = await finalize_trace(store, project, trace_id)
        summary = summary_row.__dict__
        trace = await store.get_trace(project, trace_id)

    if int(summary.get("score") or 0) == 0 or summary.get("band") == "observe":
        raise FreezeError(
            TLP_4031,
            f"trace {trace_id} is observe/score-0 and cannot be frozen",
            403,
        )

    original_events = trace["events"]
    events = [deepcopy(event) for event in original_events]
    checkpoints = await _load_checkpoints(store, events)
    _apply_redaction(events, redaction_profile)
    _apply_redaction(checkpoints, redaction_profile)

    missing = await _missing_closure(blob_store, events, checkpoints)
    if missing:
        raise FreezeError(
            TLP_4005,
            "blob/checkpoint closure incomplete; missing digests: " + ", ".join(sorted(missing)),
            400,
        )

    ledger = ReplayLedger.from_events(events)
    env_json = _env_json(checkpoints)
    members: dict[str, bytes] = {
        contracts.ESB_EVENTS: tlp_pb2.EventBatch(events=events).SerializeToString(),
        contracts.ESB_LEDGER: ledger.to_bytes(),
        contracts.ESB_ENV: env_json,
    }
    for checkpoint in checkpoints:
        name = f"{contracts.ESB_CHECKPOINT_DIR}{checkpoint.checkpoint_id}.pb"
        members[name] = checkpoint.SerializeToString()

    stream_members: dict[str, AsyncIterator[bytes]] = {}
    for digest in sorted(_blob_digests(events, checkpoints)):
        stream_members[f"blobs/{canonical.cas_path(digest)}"] = await blob_store.get(digest)

    bundle_id = new_ulid()
    created_at = datetime.datetime.now(datetime.UTC)
    expires_at = created_at + datetime.timedelta(days=ttl_days) if ttl_days is not None else None
    path = Path(bundle_root) / f"{bundle_id}.esb"

    manifest = tlp_pb2.BundleManifest(
        bundle_version=contracts.ESB_VERSION,
        trace_id=trace_id,
        source_project=project,
        source_env=summary.get("env") or "",
        replayability=_replayability(summary),
        redaction_policy_applied=redaction_profile,
        matchable=redaction_profile != "strict",
    )
    manifest.created_at.FromDatetime(created_at)
    if expires_at is not None:
        manifest.expires_at.FromDatetime(expires_at)

    written_manifest = await BundleWriter(path).write_streaming(manifest, members, stream_members)
    await store.insert_bundle(
        bundle_id=bundle_id,
        trace_id=trace_id,
        path=str(path),
        redaction=redaction_profile,
        signature=written_manifest.signature.hex(),
        created_at=created_at.isoformat(),
        expires_at=expires_at.isoformat() if expires_at is not None else None,
    )
    return _bundle_public(
        {
            "bundle_id": bundle_id,
            "trace_id": trace_id,
            "path": str(path),
            "redaction": redaction_profile,
            "signature": written_manifest.signature.hex(),
            "created_at": created_at.isoformat(),
            "expires_at": expires_at.isoformat() if expires_at is not None else None,
        },
        project,
    )


def _bundle_public(row: dict[str, Any], project: str) -> dict[str, Any]:
    bundle_id = row["bundle_id"]
    return {
        "bundle_id": bundle_id,
        "trace_id": row["trace_id"],
        "redaction": row["redaction"],
        "signature": row["signature"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "download_url": f"/api/v2/projects/{project}/bundles/{bundle_id}/download",
    }


async def _load_checkpoints(store: Any, events: list[tlp_pb2.Event]) -> list[tlp_pb2.Checkpoint]:
    checkpoints: list[tlp_pb2.Checkpoint] = []
    missing: list[str] = []
    for event in events:
        if event.WhichOneof("body") != "checkpoint":
            continue
        body = await store.get_checkpoint_body(event.checkpoint.checkpoint_id)
        if body is None:
            missing.append(event.checkpoint.cas_digest.hex() or event.checkpoint.checkpoint_id)
            continue
        checkpoint = tlp_pb2.Checkpoint()
        checkpoint.ParseFromString(body)
        checkpoints.append(checkpoint)
    if missing:
        raise FreezeError(
            TLP_4005,
            "checkpoint closure incomplete; missing digests: " + ", ".join(sorted(missing)),
            400,
        )
    return checkpoints


def _replayability(summary: dict[str, Any]) -> tlp_pb2.ReplayabilityManifest:
    manifest = tlp_pb2.ReplayabilityManifest(
        score=int(summary.get("score") or 0),
        band=summary.get("band") or "observe",
        boundary_coverage_pct=int(summary.get("boundary_coverage_pct") or 100),
    )
    raw_deductions = summary.get("deductions")
    if isinstance(raw_deductions, str) and raw_deductions:
        for item in json.loads(raw_deductions):
            manifest.deductions.append(
                tlp_pb2.Deduction(
                    code=item.get("code", ""),
                    points=int(item.get("points", 0)),
                    detail=item.get("detail", ""),
                )
            )
    return manifest


def _env_json(checkpoints: list[tlp_pb2.Checkpoint]) -> bytes:
    for checkpoint in checkpoints:
        if checkpoint.kind == tlp_pb2.Checkpoint.WORKFLOW_START and checkpoint.HasField("env"):
            env = MessageToDict(checkpoint.env, preserving_proto_field_name=True)
            return canonical.canonicalize(env)
    return canonical.canonicalize({})


def _apply_redaction(messages: list[Message], profile: str) -> None:
    if profile == "none":
        return
    for message in messages:
        _walk_values(message, lambda value: _redact_value(value, profile))


def _walk_values(message: Message, fn: Any) -> None:
    if isinstance(message, tlp_pb2.Value):
        fn(message)
        return
    for field, value in message.ListFields():
        if field.type != field.TYPE_MESSAGE:
            continue
        if field.is_repeated:
            values = value.values() if field.message_type.GetOptions().map_entry else value
            for item in values:
                if isinstance(item, Message):
                    _walk_values(item, fn)
        elif isinstance(value, Message):
            _walk_values(value, fn)


def _redact_value(value: tlp_pb2.Value, profile: str) -> None:
    if profile == "strict":
        _replace_value_with_digest_descriptor(value, detector="strict")
        return

    if value.WhichOneof("repr") == "blob":
        # Standard regex redaction cannot safely rewrite arbitrary CAS blobs while
        # preserving streaming guarantees, so freeze fails closed for blob-backed
        # payloads: keep digest/size for matching, strip exportable content.
        _replace_value_with_digest_descriptor(value, detector="standard_blob")
        return

    if value.WhichOneof("repr") != "inline":
        return
    try:
        if value.media_type == "application/json":
            payload = json.loads(value.inline.decode("utf-8"))
        elif value.media_type.startswith("text/"):
            payload = value.inline.decode("utf-8")
        else:
            return
    except (UnicodeDecodeError, json.JSONDecodeError):
        return

    redacted, redactions = redaction.apply_profile(payload, profile)
    if not redactions:
        return
    value.inline = canonical.canonicalize(redacted)
    if value.media_type.startswith("text/"):
        value.media_type = "application/json"
    for item in redactions:
        value.redactions.append(
            tlp_pb2.Redaction(json_path=item["json_path"], detector=item["detector"])
        )


def _replace_value_with_digest_descriptor(value: tlp_pb2.Value, *, detector: str) -> None:
    digest = value.digest
    size_bytes = int(value.size_bytes)
    if value.WhichOneof("repr") == "blob":
        digest = digest or value.blob.digest
        size_bytes = size_bytes or int(value.blob.size_bytes)
    replacement = {
        "__digest__": digest.hex(),
        "__len__": size_bytes,
        "__content_redacted__": True,
    }
    value.ClearField("blob")
    value.inline = canonical.canonicalize(replacement)
    value.media_type = "application/json"
    value.redactions.append(tlp_pb2.Redaction(json_path="$", detector=detector))


async def _missing_closure(
    blob_store: Any, events: list[tlp_pb2.Event], checkpoints: list[tlp_pb2.Checkpoint]
) -> set[str]:
    missing: set[str] = set()
    for digest in _blob_digests(events, checkpoints):
        if not await blob_store.has(digest):
            missing.add(digest.hex())
    return missing


def _blob_digests(events: list[tlp_pb2.Event], checkpoints: list[tlp_pb2.Checkpoint]) -> set[bytes]:
    digests: set[bytes] = set()
    for message in [*events, *checkpoints]:
        _walk_values(message, lambda value: _collect_blob_digest(value, digests))
    return digests


def _collect_blob_digest(value: tlp_pb2.Value, digests: set[bytes]) -> None:
    if value.WhichOneof("repr") == "blob":
        digests.add(value.blob.digest)
