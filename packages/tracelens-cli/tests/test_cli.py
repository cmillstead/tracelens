"""`tracelens doctor` / `tracelens ui` CLI smoke tests. Spec: docs/MILESTONE.md
S1.5 "`tracelens ui` opens browser to working UI"."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tracelens_cli import app
from tracelens_sandbox.contracts import VerifyReport
from typer.testing import CliRunner

runner = CliRunner()


def test_doctor_reports_tracelens_core_importable_and_db_writable(tmp_path):
    result = runner.invoke(
        app,
        [
            "doctor",
            "--db",
            str(tmp_path / "tracelens.db"),
            "--endpoint",
            "http://127.0.0.1:1",  # a port nothing listens on -> server check warns, not fatal
        ],
    )
    assert "tracelens_core is importable" in result.stdout
    assert "db path is writable" in result.stdout


def test_doctor_reports_unwritable_db_path_as_failure(tmp_path):
    # A path whose parent is a FILE (not a directory) can never be created.
    blocking_file = tmp_path / "blocking"
    blocking_file.write_text("x")
    bad_db_path = blocking_file / "nested" / "tracelens.db"

    result = runner.invoke(
        app,
        ["doctor", "--db", str(bad_db_path), "--endpoint", "http://127.0.0.1:1"],
    )
    assert result.exit_code == 1
    assert "NOT writable" in result.stdout


def test_ui_command_is_registered():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "ui" in result.stdout
    assert "doctor" in result.stdout
    assert "sandbox" in result.stdout


def test_ui_default_schedules_browser_open(monkeypatch, tmp_path):
    opened: list[str] = []
    monkeypatch.setattr("tracelens_cli._schedule_browser_open", opened.append)
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)

    result = runner.invoke(app, ["ui", "--db", str(tmp_path / "tracelens.db")])

    assert result.exit_code == 0
    assert opened == ["http://127.0.0.1:9090"]


def test_ui_no_open_suppresses_browser_open(monkeypatch, tmp_path):
    opened: list[str] = []
    monkeypatch.setattr("tracelens_cli._schedule_browser_open", opened.append)
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)

    result = runner.invoke(app, ["ui", "--no-open", "--db", str(tmp_path / "tracelens.db")])

    assert result.exit_code == 0
    assert opened == []


@dataclass
class _FakeHarnessResult:
    events: list[object]
    spool_dir: Path
    harness_error: str | None = None


class _FakeBundleReader:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> _FakeBundleReader:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def test_sandbox_run_invokes_harness(monkeypatch, tmp_path):
    bundle = tmp_path / "trace.esb"
    bundle.write_bytes(b"fake")
    calls: list[tuple[str, Path, float, bool]] = []

    def fake_run_harness(spec, *, keep_spool=False):
        calls.append((spec.entrypoint, spec.cwd, spec.timeout_s, spec.allow_network))
        assert keep_spool is True
        return _FakeHarnessResult(events=[object(), object()], spool_dir=tmp_path / "spool")

    monkeypatch.setattr("tracelens_sandbox.bundle.BundleReader", _FakeBundleReader)
    monkeypatch.setattr("tracelens_sandbox.harness.run_harness", fake_run_harness)

    result = runner.invoke(
        app,
        [
            "sandbox",
            "run",
            str(bundle),
            "--entrypoint",
            "app.py:main",
            "--cwd",
            str(tmp_path),
            "--timeout",
            "1.5",
            "--allow-net",
        ],
    )

    assert result.exit_code == 0
    assert "Harness run complete" in result.stdout
    assert calls == [("app.py:main", tmp_path.resolve(), 1.5, True)]


def test_sandbox_run_reports_harness_error(monkeypatch, tmp_path):
    bundle = tmp_path / "trace.esb"
    bundle.write_bytes(b"fake")

    def fake_run_harness(spec, *, keep_spool=False):
        _ = (spec, keep_spool)
        return _FakeHarnessResult(
            events=[],
            spool_dir=tmp_path / "spool",
            harness_error="harness child exited 1: boom",
        )

    monkeypatch.setattr("tracelens_sandbox.bundle.BundleReader", _FakeBundleReader)
    monkeypatch.setattr("tracelens_sandbox.harness.run_harness", fake_run_harness)

    result = runner.invoke(app, ["sandbox", "run", str(bundle), "--entrypoint", "app.py:main"])

    assert result.exit_code == 1
    assert "harness child exited 1: boom" in result.stdout


def test_sandbox_verify_prints_summary(monkeypatch, tmp_path):
    bundle = tmp_path / "trace.esb"
    bundle.write_bytes(b"fake")
    calls: list[tuple[str, str | None, Path | None, float, bool]] = []

    def fake_verify(bundle_path, *, entrypoint=None, cwd=None, timeout_s=10.0, allow_network=False):
        calls.append((bundle_path, entrypoint, cwd, timeout_s, allow_network))
        return VerifyReport(ok=True, boundary_calls_checked=3)

    monkeypatch.setattr("tracelens_sandbox.verify.verify", fake_verify)
    monkeypatch.setattr(
        "tracelens_sandbox.verify.summarize_report",
        lambda report: f"checked {report.boundary_calls_checked}",
    )

    result = runner.invoke(
        app,
        [
            "sandbox",
            "verify",
            str(bundle),
            "--entrypoint",
            "app.py:main",
            "--cwd",
            str(tmp_path),
            "--timeout",
            "2.5",
        ],
    )

    assert result.exit_code == 0
    assert "checked 3" in result.stdout
    assert calls == [(str(bundle), "app.py:main", tmp_path, 2.5, False)]


def test_sandbox_verify_reports_failure(monkeypatch, tmp_path):
    bundle = tmp_path / "trace.esb"
    bundle.write_bytes(b"fake")

    def fake_verify(bundle_path, *, entrypoint=None, cwd=None, timeout_s=10.0, allow_network=False):
        _ = (bundle_path, entrypoint, cwd, timeout_s, allow_network)
        return VerifyReport(ok=False, harness_error="harness child emitted no TraceLens events")

    monkeypatch.setattr("tracelens_sandbox.verify.verify", fake_verify)
    monkeypatch.setattr(
        "tracelens_sandbox.verify.summarize_report",
        lambda report: report.harness_error,
    )

    result = runner.invoke(app, ["sandbox", "verify", str(bundle), "--entrypoint", "app.py:main"])

    assert result.exit_code == 1
    assert "harness child emitted no TraceLens events" in result.stdout
