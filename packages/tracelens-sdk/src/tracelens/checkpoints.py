"""WORKFLOW_START checkpoint assembly. Spec: SPEC_2 §7.6 (Checkpoint, EnvManifest,
CofrEntries), SPEC_3 §9.3 ("WORKFLOW_START checkpoint assembled automatically:
registered state scopes + COFR store wrappers + EnvManifest collection").

S1.3 scope: this module wires the seams part c (`tracelens.state()`,
`tracelens.wrap_memory()`, record-mode primitives) will fill in.
`registered_scopes()` / `cofr_snapshots()` return empty dicts for now — no
state-registration or COFR-wrapper machinery exists yet — so a S1.3 checkpoint
always has `state={}` and `memory={}`, but `env` is real (envmanifest.collect())
and `checkpoint_id`/`kind` are always populated. That keeps
`build_start_checkpoint()` the single seam every future scope/COFR registration
plugs into without changing its call sites in `tracelens/__init__.py`.
"""

from __future__ import annotations

from tracelens_core import envmanifest
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_core.ids import new_ulid


def registered_scopes() -> dict[str, object]:
    """Placeholder seam for `tracelens.state(scope, obj)` registrations (part c).
    Returns scope_name -> object-to-be-canonicalized. Empty until part c lands."""
    return {}


def cofr_snapshots() -> dict[str, object]:
    """Placeholder seam for `tracelens.wrap_memory(store, name)` COFR proxies
    (part c). Returns store_name -> {key: value} first-read entries. Empty
    until part c lands."""
    return {}


def build_start_checkpoint(
    *,
    env_var_allowlist: list[str] | None = None,
    secret_names: list[str] | None = None,
) -> tlp_pb2.Checkpoint:
    """Assemble a WORKFLOW_START Checkpoint: registered state scopes (empty
    seam for now) + COFR store wrappers (empty seam for now) + EnvManifest
    collection (real, via `tracelens_core.envmanifest.collect()`).

    Values in `state`/`memory` maps, when non-empty, are JSON payloads run
    through `tracelens_core.values` conventions elsewhere; since both seams
    are empty in S1.3 this function never needs to build a Value itself.
    """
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
    # registered_scopes()/cofr_snapshots() are empty dicts in S1.3; when part c
    # populates them, callers will thread Value-building through here. Nothing
    # to add to `checkpoint.state` / `checkpoint.memory` yet.
    return checkpoint
