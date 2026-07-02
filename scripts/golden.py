#!/usr/bin/env python3
"""Golden-fixture harness (`make golden`). Spec: SPEC_7 §27.2; CLAUDE.md workflow.

Regenerates examples/golden/<name>.jsonl by running each examples/<name>_demo
against its recorded cassette, then semantic-compares (ids/timestamps/lamport
ignored; everything else exact). Regeneration is DELIBERATE: review diffs like
source code. `--check` mode compares without writing (CI).

Semantic compare contract (also used by the S2.3 verify gate):
  strip: event_id, span_id, parent_span_id, trace_id, wall_time, lamport, seq,
         checkpoint ids, sdk.version
  keep:  body type sequence, boundary_ids, invocation_index, payload content,
         determinism/effect, capture_mode, derived_from transforms (not event_ids)
"""

from __future__ import annotations

import argparse
import sys

VOLATILE = {
    "eventId",
    "spanId",
    "parentSpanId",
    "traceId",
    "wallTime",
    "lamport",
    "seq",
    "checkpointId",
    "startCheckpointId",
    "finalCheckpointId",
}


def strip_volatile(ev: dict) -> dict:
    def walk(o):
        if isinstance(o, dict):
            return {
                k: walk(v)
                for k, v in o.items()
                if k not in VOLATILE and not (k == "version" and "lang" in o)
            }
        if isinstance(o, list):
            return [walk(x) for x in o]
        return o

    return walk(ev)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.parse_args()
    print(
        "golden: no demo/cassette pairs registered yet (S1.6). "
        "Register in DEMOS below as adapters land.",
        file=sys.stderr,
    )
    return 0


DEMOS: dict[str, str] = {
    # "openai": "examples/openai_demo/app.py",   # S1.6
}

if __name__ == "__main__":
    sys.exit(main())
