"""Run the S1.5 browser e2e against a real local TraceLens server.

The harness starts FastAPI on an ephemeral port with temp SQLite/CAS storage,
then lets the Playwright spec trigger `examples/record_demo` after the empty
onboarding screen has connected to the live WS channel. This keeps the test
deterministic while exercising the same one-port UI/API stack as `tracelens ui`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from tracelens_server.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
RECORD_DEMO_DIR = REPO_ROOT / "examples" / "record_demo"
UI_DIR = REPO_ROOT / "ui"
SEED_TIMEOUT_S = 60.0
TRACE_QUERY_TIMEOUT_S = 20.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ServerThread:
    def __init__(self, *, db_path: Path, blob_root: Path, port: int | None = None) -> None:
        app = create_app(
            db_path=str(db_path),
            blob_root=str(blob_root),
            sweep_interval_s=3600.0,
            spool_dir=str(db_path.parent / "no-spool"),
        )
        self.host = "127.0.0.1"
        self.port = port if port is not None else _free_port()
        config = uvicorn.Config(app, host=self.host, port=self.port, log_level="warning")
        self.server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if getattr(self.server, "started", False):
                return
            time.sleep(0.02)
        raise RuntimeError("ui e2e server did not start within 10s")

    def stop(self) -> None:
        self.server.should_exit = True
        self._thread.join(timeout=10.0)


def run_record_demo(endpoint: str) -> str:
    module_name = "_tracelens_record_demo_app"
    spec = importlib.util.spec_from_file_location(module_name, RECORD_DEMO_DIR / "app.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load examples/record_demo/app.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        return str(module.main(endpoint=endpoint))
    finally:
        sys.modules.pop(module_name, None)


def wait_for_trace(endpoint: str, trace_id: str) -> None:
    deadline = time.monotonic() + TRACE_QUERY_TIMEOUT_S
    url = f"{endpoint}/api/v2/projects/record-demo/traces/{trace_id}"
    last_status = "not requested"
    while time.monotonic() < deadline:
        response = httpx.get(url, timeout=2.0)
        last_status = f"HTTP {response.status_code}"
        if response.status_code == 200:
            return
        time.sleep(0.05)
    raise RuntimeError(f"seeded trace {trace_id} never became queryable ({last_status})")


def write_json_atomic(path: Path, payload: dict[str, str]) -> None:
    tmp_path = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    tmp_path.write_text(json.dumps(payload))
    os.replace(tmp_path, path)


def seed_on_trigger(
    endpoint: str, trigger_path: Path, result_path: Path, stop: threading.Event
) -> None:
    deadline = time.monotonic() + SEED_TIMEOUT_S
    while time.monotonic() < deadline and not stop.is_set():
        if trigger_path.exists():
            try:
                trace_id = run_record_demo(endpoint)
                wait_for_trace(endpoint, trace_id)
                write_json_atomic(result_path, {"project": "record-demo", "trace_id": trace_id})
            except Exception as exc:  # pragma: no cover - exercised by e2e failure output.
                write_json_atomic(result_path, {"error": repr(exc)})
            return
        time.sleep(0.05)
    if not stop.is_set():
        write_json_atomic(
            result_path, {"error": f"seed trigger was not written within {SEED_TIMEOUT_S:.0f}s"}
        )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="Port to bind; 0 chooses a free port.")
    parser.add_argument("--headed", action="store_true", help="Run Playwright headed.")
    parser.add_argument("--debug", action="store_true", help="Run Playwright with --debug.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    with tempfile.TemporaryDirectory(prefix="tracelens-ui-e2e-") as tmp:
        tmp_path = Path(tmp)
        server = ServerThread(
            db_path=tmp_path / "tracelens.db",
            blob_root=tmp_path / "blobs",
            port=args.port or None,
        )
        server.start()
        stop_seed = threading.Event()
        trigger_path = tmp_path / "seed-record-demo.trigger"
        result_path = tmp_path / "seed-record-demo.json"
        seeder = threading.Thread(
            target=seed_on_trigger,
            args=(server.base_url, trigger_path, result_path, stop_seed),
            daemon=True,
        )
        seeder.start()
        try:
            env = os.environ.copy()
            env.update(
                {
                    "PLAYWRIGHT_BASE_URL": server.base_url,
                    "TRACELENS_E2E_PROJECT": "record-demo",
                    "TRACELENS_E2E_SEED_TRIGGER": str(trigger_path),
                    "TRACELENS_E2E_SEED_RESULT": str(result_path),
                }
            )
            cmd = ["npm", "--prefix", str(UI_DIR), "run", "test:e2e"]
            extra: list[str] = []
            if args.headed:
                extra.append("--headed")
            if args.debug:
                extra.append("--debug")
            if extra:
                cmd.append("--")
                cmd.extend(extra)
            return subprocess.run(cmd, cwd=REPO_ROOT, env=env, check=False).returncode
        finally:
            stop_seed.set()
            seeder.join(timeout=5.0)
            server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
