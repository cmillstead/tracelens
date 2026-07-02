"""EnvManifest collection. Spec: SPEC_2 §7.6 — pins the world a trace was recorded against.
Collection must be best-effort everywhere: it never raises, even with no git repo (CLAUDE.md
rule 12 spirit — never crash the host app).
"""

from __future__ import annotations

import os

from tracelens_core import envmanifest


def test_collect_shape():
    m = envmanifest.collect()
    assert set(m.keys()) == {
        "git",
        "runtime",
        "packages",
        "env_vars",
        "model_pins",
        "index_pins",
        "prompt_pins",
        "tool_pins",
        "secret_names",
    }
    assert set(m["git"].keys()) == {"commit", "dirty", "remote", "branch"}
    assert set(m["runtime"].keys()) == {"os", "arch", "runtime_version"}
    assert m["model_pins"] == []
    assert m["index_pins"] == []
    assert m["prompt_pins"] == []
    assert m["tool_pins"] == []


def test_collect_inside_repo_has_git_data():
    # This test runs with cwd inside the tracelens-core package, itself inside the repo,
    # so git data should be genuinely present.
    m = envmanifest.collect()
    git = m["git"]
    assert len(git["commit"]) == 40, "expected a full git commit SHA"
    assert isinstance(git["dirty"], bool)
    assert isinstance(git["branch"], str)
    assert isinstance(git["remote"], str)


def test_collect_runtime_populated():
    m = envmanifest.collect()
    assert m["runtime"]["os"]
    assert m["runtime"]["arch"]
    assert m["runtime"]["runtime_version"]


def test_collect_packages_nonempty_and_stringy():
    m = envmanifest.collect()
    assert len(m["packages"]) > 0
    for name, version in m["packages"].items():
        assert isinstance(name, str) and name
        assert isinstance(version, str)


def test_env_var_allowlist_filters_missing_and_present():
    os.environ["TRACELENS_TEST_ALLOWED"] = "visible-value"
    os.environ.pop("TRACELENS_TEST_ABSENT", None)  # ensure genuinely missing
    os.environ["TRACELENS_TEST_SECRET"] = "should-never-appear"
    try:
        m = envmanifest.collect(
            env_var_allowlist=["TRACELENS_TEST_ALLOWED", "TRACELENS_TEST_ABSENT"]
        )
        assert m["env_vars"] == {"TRACELENS_TEST_ALLOWED": "visible-value"}
        assert "TRACELENS_TEST_ABSENT" not in m["env_vars"]
        assert "TRACELENS_TEST_SECRET" not in m["env_vars"]
    finally:
        del os.environ["TRACELENS_TEST_ALLOWED"]
        del os.environ["TRACELENS_TEST_SECRET"]


def test_no_allowlist_yields_empty_env_vars():
    m = envmanifest.collect()
    assert m["env_vars"] == {}


def test_secret_names_are_pass_through_only():
    m = envmanifest.collect(secret_names=["OPENAI_API_KEY", "ANTHROPIC_API_KEY"])
    assert m["secret_names"] == ["OPENAI_API_KEY", "ANTHROPIC_API_KEY"]
    # no secret values anywhere in the manifest
    assert "OPENAI_API_KEY" not in m["env_vars"]


def test_no_secret_names_yields_empty_list():
    m = envmanifest.collect()
    assert m["secret_names"] == []


def test_collect_never_raises_outside_git_repo(tmp_path, monkeypatch):
    # cwd with no .git anywhere above it in the tmp tree: git commands fail cleanly, and the
    # function must still return well-shaped empty git fields rather than raising.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    m = envmanifest.collect()
    assert m["git"] in ({"commit": "", "dirty": False, "remote": "", "branch": ""},)
    # runtime/packages still collected fine regardless of git state
    assert m["runtime"]["os"]
    assert len(m["packages"]) > 0
