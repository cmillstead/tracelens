"""WORKFLOW_START checkpoint assembly. Spec: SPEC_2 §7.6 (Checkpoint, EnvManifest,
CofrEntries), SPEC_3 §9.3 ("WORKFLOW_START checkpoint assembled automatically:
registered state scopes + COFR store wrappers + EnvManifest collection").

S1.3 part c: `registered_scopes()` reads `tracelens.record`'s `state(scope, obj)`
registry; `cofr_snapshots()` reads `tracelens.record`'s `wrap_memory(...)`
proxy registry. `build_start_checkpoint()` threads both into
`checkpoint.state`/`checkpoint.memory`.
"""

from __future__ import annotations

import copy
import logging

from tracelens_core import envmanifest
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid

logger = logging.getLogger("tracelens")
_warned_scopes: set[str] = set()


def registered_scopes() -> dict[str, object]:
    """Reads `tracelens.state(scope, obj)` registrations from `tracelens.record`.
    Returns scope_name -> the raw (not yet deep-copied) registered object."""
    from tracelens import record

    return record.registered_scopes()


def cofr_snapshots() -> dict[str, dict[str, tlp_pb2.Value]]:
    """Reads all `tracelens.wrap_memory(store, name)` proxies' COFR entries
    from `tracelens.record`. Returns store_name -> {key: Value}."""
    from tracelens import record

    return record.cofr_snapshots()


def build_start_checkpoint(
    *,
    env_var_allowlist: list[str] | None = None,
    secret_names: list[str] | None = None,
) -> tlp_pb2.Checkpoint:
    """Assemble a WORKFLOW_START Checkpoint: registered state scopes + COFR
    store wrappers + EnvManifest collection (real, via
    `tracelens_core.envmanifest.collect()`).

    Each registered state scope is deep-copied BEFORE being turned into a
    Value (`tracelens_core.values.build_value_sync`), so later mutation of the
    live object never retroactively changes what was checkpointed. A scope
    whose object isn't JSON-serializable is skipped with a warn-once (per
    scope name) rather than crashing (CLAUDE.md rule 12) — the rest of the
    checkpoint still gets built.
    """
    from tracelens_core.values import build_value_sync

    manifest_dict = envmanifest.collect(
        env_var_allowlist=env_var_allowlist,
        secret_names=secret_names,
    )
    env_manifest = tlp_pb2.EnvManifest(
        git=tlp_pb2.GitInfo(**manifest_dict["git"]),
        runtime=tlp_pb2.RuntimeInfo(**manifest_dict["runtime"]),
        packages=manifest_dict["packages"],
        env_vars=manifest_dict["env_vars"],
        secret_names=manifest_dict["secret_names"],
    )

    checkpoint = tlp_pb2.Checkpoint(
        checkpoint_id=new_ulid(),
        kind=tlp_pb2.Checkpoint.WORKFLOW_START,
        env=env_manifest,
    )

    for scope, obj in registered_scopes().items():
        try:
            snapshot = copy.deepcopy(obj)
            value = build_value_sync(snapshot, "application/json")
        except Exception:  # noqa: BLE001 - never crash the host app (rule 12)
            if scope not in _warned_scopes:
                _warned_scopes.add(scope)
                logger.warning(
                    "tracelens: state scope %r is not JSON-serializable; skipped in checkpoint",
                    scope,
                )
            continue
        checkpoint.state[scope].CopyFrom(value)

    for store_name, entries in cofr_snapshots().items():
        if not entries:
            continue
        cofr = tlp_pb2.CofrEntries()
        for key, value in entries.items():
            cofr.entries[key].CopyFrom(value)
        checkpoint.memory[store_name].CopyFrom(tlp_pb2.MemorySnapshot(cofr=cofr))

    return checkpoint
