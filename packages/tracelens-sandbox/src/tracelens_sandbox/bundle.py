"""Execution Snapshot Bundle (ESB) reader/writer. Spec: SPEC_5 §15.

Freeze FAILS on incomplete blob closure. Sandbox REFUSES unsigned/tampered/expired
bundles. Secrets travel as names only. Production->laptop is data exfiltration:
redaction profile is applied at freeze, recorded in the manifest.
"""

from __future__ import annotations


class BundleReader:
    def __init__(self, path: str) -> None:
        raise NotImplementedError("S2.1 — implement per SPEC_5 §15")


class BundleWriter:
    def __init__(self, path: str) -> None:
        raise NotImplementedError("S2.1 — implement per SPEC_5 §15")
