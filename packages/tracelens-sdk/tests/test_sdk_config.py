"""config.py: precedence matrix. Spec: SPEC_3 §9.5."""

from __future__ import annotations

import dataclasses

import pytest
from tracelens.config import Config, resolve


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for suffix in (
        "API_KEY",
        "ENDPOINT",
        "PROJECT",
        "ENV",
        "MODE",
        "DISABLED",
        "CAPTURE_CONTENT",
        "SAMPLE",
    ):
        monkeypatch.delenv(f"TRACELENS_{suffix}", raising=False)


def test_defaults_when_nothing_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.tracelens/config.toml
    cfg = resolve()
    assert cfg.mode == "observe"
    assert cfg.endpoint == "http://localhost:9090"
    assert cfg.sample == 1.0


def test_home_toml_overrides_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    home_dir = tmp_path / ".tracelens"
    home_dir.mkdir()
    (home_dir / "config.toml").write_text('project = "from-home-toml"\nmode = "record"\n')
    cfg = resolve()
    assert cfg.project == "from-home-toml"
    assert cfg.mode == "record"


def test_cwd_toml_overrides_home_toml(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".tracelens").mkdir(parents=True)
    (tmp_path / "home" / ".tracelens" / "config.toml").write_text('project = "from-home"\n')

    workdir = tmp_path / "cwd"
    workdir.mkdir()
    (workdir / "tracelens.toml").write_text('project = "from-cwd"\n')
    monkeypatch.chdir(workdir)

    cfg = resolve()
    assert cfg.project == "from-cwd"


def test_env_overrides_toml(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tracelens.toml").write_text('project = "from-toml"\n')
    monkeypatch.setenv("TRACELENS_PROJECT", "from-env")

    cfg = resolve()
    assert cfg.project == "from-env"


def test_kwargs_override_everything(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tracelens.toml").write_text('project = "from-toml"\n')
    monkeypatch.setenv("TRACELENS_PROJECT", "from-env")

    cfg = resolve(project="from-kwargs")
    assert cfg.project == "from-kwargs"


def test_env_bool_and_float_coercion(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRACELENS_DISABLED", "true")
    monkeypatch.setenv("TRACELENS_SAMPLE", "0.25")

    cfg = resolve()
    assert cfg.disabled is True
    assert cfg.sample == 0.25


def test_config_is_frozen():
    cfg = Config(project="x")
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.project = "y"  # type: ignore[misc]


def test_malformed_toml_does_not_crash(tmp_path, monkeypatch):
    # CLAUDE.md rule 12: config loading must never crash the host app.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tracelens.toml").write_text("not valid toml {{{")
    cfg = resolve(project="fallback-project")
    assert cfg.project == "fallback-project"
