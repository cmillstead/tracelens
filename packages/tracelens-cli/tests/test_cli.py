"""`tracelens doctor` / `tracelens ui` CLI smoke tests. Spec: docs/MILESTONE.md
S1.5 "`tracelens ui` opens browser to working UI"."""

from __future__ import annotations

from tracelens_cli import app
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


def test_sandbox_commands_are_honest_s2_3_stubs(tmp_path):
    bundle = tmp_path / "trace.esb"
    bundle.write_bytes(b"not a real bundle")

    run = runner.invoke(app, ["sandbox", "run", str(bundle), "--entrypoint", "app:main"])
    verify = runner.invoke(app, ["sandbox", "verify", str(bundle), "--entrypoint", "app:main"])

    assert run.exit_code == 2
    assert verify.exit_code == 2
    assert "S2.3" in run.stdout
    assert "S2.3" in verify.stdout
