"""Environment manifest collection. Spec: SPEC_2 §7.6 (EnvManifest), SPEC_5 §15 (env.json).

EnvManifest pins the world a trace was recorded against (git state, runtime, packages,
allowlisted env vars, model/index/prompt/tool pins, secret names) so replay can warn/refuse
on mismatch (SPEC_2 Gap 6). Collection is ALWAYS best-effort: a host app must never crash or
block because git/package metadata could not be gathered (CLAUDE.md rule 12 spirit). Secret
*values* are never captured here — `secret_names` is a pass-through list of names only
(CLAUDE.md rule 11).
"""

from __future__ import annotations

import importlib.metadata
import os
import platform
import subprocess

_GIT_TIMEOUT_SECONDS = 2.0


def _run_git(args: list[str]) -> str | None:
    """Run a git command with a short timeout. Returns stripped stdout, or None on any failure."""
    try:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _collect_git() -> dict:
    """Best-effort git info. Any failure (not a repo, no git binary, timeout) yields empty."""
    commit = _run_git(["rev-parse", "HEAD"]) or ""
    status = _run_git(["status", "--porcelain"])
    dirty = bool(status) if status is not None else False
    remote = _run_git(["remote", "get-url", "origin"]) or ""
    branch = _run_git(["branch", "--show-current"]) or ""
    return {"commit": commit, "dirty": dirty, "remote": remote, "branch": branch}


def _collect_runtime() -> dict:
    """Best-effort runtime info via the platform module."""
    try:
        os_name = platform.system()
    except Exception:
        os_name = ""
    try:
        arch = platform.machine()
    except Exception:
        arch = ""
    try:
        runtime_version = platform.python_version()
    except Exception:
        runtime_version = ""
    return {"os": os_name, "arch": arch, "runtime_version": runtime_version}


def _collect_packages() -> dict[str, str]:
    """Best-effort resolved package versions via importlib.metadata."""
    packages: dict[str, str] = {}
    try:
        for dist in importlib.metadata.distributions():
            try:
                name = dist.metadata["Name"]
                version = dist.version
            except Exception:
                continue
            if not name:
                continue
            packages[name] = version or ""
    except Exception:
        return {}
    return packages


def _collect_env_vars(allowlist: list[str] | None) -> dict[str, str]:
    """Only allowlisted names are ever read; missing ones are omitted. Never captures secrets."""
    if not allowlist:
        return {}
    env_vars: dict[str, str] = {}
    for name in allowlist:
        value = os.environ.get(name)
        if value is not None:
            env_vars[name] = value
    return env_vars


def collect(
    env_var_allowlist: list[str] | None = None,
    secret_names: list[str] | None = None,
) -> dict:
    """Collect an EnvManifest-shaped dict (SPEC_2 §7.6).

    Best-effort everywhere: never raises. `env_var_allowlist` restricts which env vars are
    read (missing ones are simply omitted); `secret_names` is a pass-through list of names
    only — secret values are never captured by this function.
    """
    return {
        "git": _collect_git(),
        "runtime": _collect_runtime(),
        "packages": _collect_packages(),
        "env_vars": _collect_env_vars(env_var_allowlist),
        "model_pins": [],
        "index_pins": [],
        "prompt_pins": [],
        "tool_pins": [],
        "secret_names": list(secret_names) if secret_names else [],
    }
