"""Config resolution. Spec: SPEC_3 §9.5.

Precedence (highest wins): explicit kwargs > env vars (`TRACELENS_*`) >
./tracelens.toml > ~/.tracelens/config.toml > built-in defaults.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

ENV_PREFIX = "TRACELENS_"

# Maps Config field name -> env var suffix (appended to ENV_PREFIX) per SPEC_3 §9.5's
# explicit list: API_KEY, ENDPOINT, PROJECT, ENV, MODE, DISABLED, CAPTURE_CONTENT, SAMPLE.
_ENV_VAR_MAP: dict[str, str] = {
    "api_key": "API_KEY",
    "endpoint": "ENDPOINT",
    "project": "PROJECT",
    "env": "ENV",
    "mode": "MODE",
    "disabled": "DISABLED",
    "capture_content": "CAPTURE_CONTENT",
    "sample": "SAMPLE",
}

_BOOL_FIELDS = {
    "disabled",
    "capture_content",
    "patch_time",
    "patch_random",
    "patch_uuid",
    "socket_audit",
}
_FLOAT_FIELDS = {"sample", "flush_interval_s"}
_INT_FIELDS = {"max_queue"}
_LIST_FIELDS = {"record_triggers"}


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    project: str | None = None
    endpoint: str = "http://localhost:9090"
    api_key: str | None = None
    env: str = "dev"
    mode: str = "observe"  # observe | record
    record_triggers: tuple[str, ...] = ("failure",)
    capture_content: bool = True
    redact: object = None
    sample: float = 1.0
    max_queue: int = 10_000
    flush_interval_s: float = 0.5
    transport: str = "http"  # http | file | sqlite | stdout | none
    patch_time: bool = False
    patch_random: bool = False
    patch_uuid: bool = False
    socket_audit: bool = False
    on_error: str = "warn"
    disabled: bool = False

    def __post_init__(self) -> None:
        # Frozen dataclass: normalize record_triggers to a tuple even if a list
        # was passed, so the config instance stays hashable/immutable.
        if isinstance(self.record_triggers, list):
            object.__setattr__(self, "record_triggers", tuple(self.record_triggers))


_FIELD_NAMES = {f.name for f in fields(Config)}


def _from_env() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field_name, suffix in _ENV_VAR_MAP.items():
        raw = os.environ.get(ENV_PREFIX + suffix)
        if raw is None:
            continue
        out[field_name] = _coerce(field_name, raw)
    return out


def _coerce(field_name: str, raw: str) -> Any:
    if field_name in _BOOL_FIELDS:
        return _parse_bool(raw)
    if field_name in _FLOAT_FIELDS:
        return float(raw)
    if field_name in _INT_FIELDS:
        return int(raw)
    if field_name in _LIST_FIELDS:
        return tuple(x.strip() for x in raw.split(",") if x.strip())
    return raw


def _load_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        # Config loading must never crash the host app (CLAUDE.md rule 12).
        return {}
    # Allow either a flat table or a `[tracelens]` section.
    section = data.get("tracelens", data)
    return {k: v for k, v in section.items() if k in _FIELD_NAMES}


def resolve(**kwargs: Any) -> Config:
    """Resolve a Config from kwargs > env > ./tracelens.toml > ~/.tracelens/config.toml
    > defaults. Unknown kwargs are ignored (forward-compat with future SPEC_3 §9.1
    init() options not yet modeled as Config fields)."""
    merged: dict[str, Any] = {}

    merged.update(_load_toml(Path.home() / ".tracelens" / "config.toml"))
    merged.update(_load_toml(Path.cwd() / "tracelens.toml"))
    merged.update(_from_env())
    merged.update({k: v for k, v in kwargs.items() if v is not None and k in _FIELD_NAMES})

    return Config(**merged)


def with_overrides(base: Config, **kwargs: Any) -> Config:
    """Return a copy of `base` with non-None kwargs overridden. Useful for tests
    that want a Config starting from defaults without touching env/files."""
    overrides = {k: v for k, v in kwargs.items() if v is not None and k in _FIELD_NAMES}
    return replace(base, **overrides)
