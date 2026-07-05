"""S2.3 harness verification tests."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from google.protobuf.json_format import MessageToDict, ParseDict
from tracelens_core import canonical
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_sandbox import contracts
from tracelens_sandbox.bundle import BundleWriter
from tracelens_sandbox.harness import HarnessSpec, run_harness
from tracelens_sandbox.ledger import ReplayLedger
from tracelens_sandbox.verify import summarize_report, verify

APP = """
from pathlib import Path
import os
import time

import tracelens
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport

ANSWER = {answer!r}
SLEEP = {sleep!r}
ASSERT_NO_SECRET = {assert_no_secret!r}


def _init(out_dir: Path) -> None:
    tracelens.init(project="verify-test", mode="record", transport="none")
    cfg = Config(project="verify-test", mode="record", transport="none", flush_interval_s=0.01)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def main(out_dir=None):
    if ASSERT_NO_SECRET and os.environ.get("TRACE_TEST_SECRET"):
        raise RuntimeError("parent secret leaked into child")
    if SLEEP:
        time.sleep(SLEEP)
    out = Path(out_dir)
    _init(out)
    with tracelens.workflow("verify-demo", input={{"msg": "hello"}}) as wf:
        with tracelens.step(
            "answer",
            input={{"prompt": "hello"}},
            determinism="deterministic",
            effect="pure",
        ) as step:
            step.set_output({{"answer": ANSWER}})
        wf.set_output({{"status": "ok"}})
    tracelens.flush(timeout_s=5.0)
    tracelens.shutdown()
    return wf.trace_id
"""


def _write_app(
    root: Path, *, answer: str = "ok", sleep: float = 0, assert_no_secret: bool = False
) -> None:
    (root / "app.py").write_text(
        APP.format(answer=answer, sleep=sleep, assert_no_secret=assert_no_secret),
        encoding="utf-8",
    )


def _bundle_from_app(root: Path, tmp_path: Path) -> Path:
    run = run_harness(HarnessSpec(entrypoint="app.py:main", cwd=root, timeout_s=5.0))
    assert run.harness_error is None
    bundle = tmp_path / "trace.esb"
    events = run.events
    checkpoints = _checkpoints(events)
    members = {
        contracts.ESB_EVENTS: tlp_pb2.EventBatch(events=events).SerializeToString(),
        contracts.ESB_LEDGER: ReplayLedger.from_events(events).to_bytes(),
        contracts.ESB_ENV: _env_json(checkpoints),
    }
    for checkpoint in checkpoints:
        members[f"{contracts.ESB_CHECKPOINT_DIR}{checkpoint.checkpoint_id}.pb"] = (
            checkpoint.SerializeToString()
        )
    manifest = tlp_pb2.BundleManifest(
        bundle_version=contracts.ESB_VERSION,
        trace_id=events[0].trace_id,
        source_project=events[0].project_id,
        redaction_policy_applied="none",
        matchable=True,
    )
    manifest.created_at.FromDatetime(datetime.datetime.now(datetime.UTC))
    BundleWriter(bundle, signing_key_path=tmp_path / "fixture-key").write(manifest, members)
    return bundle


def _checkpoints(events: list[tlp_pb2.Event]) -> list[tlp_pb2.Checkpoint]:
    checkpoints = []
    for event in events:
        if event.WhichOneof("body") != "checkpoint":
            continue
        checkpoint = tlp_pb2.Checkpoint()
        ParseDict(json.loads(event.attributes["checkpoint_json"].s), checkpoint)
        checkpoints.append(checkpoint)
    return checkpoints


def _env_json(checkpoints: list[tlp_pb2.Checkpoint]) -> bytes:
    for checkpoint in checkpoints:
        if checkpoint.HasField("env"):
            return canonical.canonicalize(
                MessageToDict(checkpoint.env, preserving_proto_field_name=True)
            )
    return canonical.canonicalize({})


def test_harness_child_gets_isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_TEST_SECRET", "do-not-leak")
    _write_app(tmp_path, assert_no_secret=True)

    run = run_harness(HarnessSpec(entrypoint="app.py:main", cwd=tmp_path, timeout_s=5.0))

    assert run.harness_error is None
    assert run.events


def test_verify_reports_first_divergence_for_one_line_change(tmp_path):
    _write_app(tmp_path, answer="ok")
    bundle = _bundle_from_app(tmp_path, tmp_path)
    _write_app(tmp_path, answer="changed")

    report = verify(str(bundle), entrypoint="app.py:main", cwd=tmp_path, timeout_s=5.0)

    assert not report.ok
    assert report.harness_error is None
    assert report.first_divergence is not None
    summary = summarize_report(report)
    assert summary.startswith("first divergence:")
    assert "app.py:" in summary


def test_verify_timeout_is_harness_error_not_divergence(tmp_path):
    _write_app(tmp_path, answer="ok")
    bundle = _bundle_from_app(tmp_path, tmp_path)
    _write_app(tmp_path, sleep=2)

    report = verify(str(bundle), entrypoint="app.py:main", cwd=tmp_path, timeout_s=0.05)

    assert not report.ok
    assert report.harness_error == "harness timeout after 0.05s"
    assert report.first_divergence is None


def test_verify_uses_sidecar_entrypoint(tmp_path):
    _write_app(tmp_path, answer="ok")
    bundle = _bundle_from_app(tmp_path, tmp_path)
    (tmp_path / "verify.json").write_text(
        json.dumps(
            {
                "version": 1,
                "bundles": {
                    "trace.esb": {
                        "entrypoint": "app.py:main",
                        "cwd": str(tmp_path),
                        "timeout_s": 5.0,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    report = verify(str(bundle))

    assert report.ok


def test_verify_without_entrypoint_or_sidecar_reports_harness_error(tmp_path):
    report = verify(str(tmp_path / "missing.esb"))

    assert not report.ok
    assert "no entrypoint" in report.harness_error


def test_verify_relative_cwd_is_user_relative(tmp_path, monkeypatch):
    _write_app(tmp_path, answer="ok")
    bundle = _bundle_from_app(tmp_path, tmp_path)
    monkeypatch.chdir(tmp_path)

    report = verify(str(bundle), entrypoint="app.py:main", cwd=".", timeout_s=5.0)

    assert report.ok
