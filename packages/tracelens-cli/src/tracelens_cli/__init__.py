"""TraceLens CLI. Spec: SPEC_6 §22 (CLI); docs/MILESTONE.md S1.5 item
"`tracelens ui` opens browser to working UI".

Entry point: `tracelens = "tracelens_cli:app"` (packages/tracelens-cli/pyproject.toml
`[project.scripts]`).
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(
    name="tracelens",
    help="TraceLens — the developer control plane for AI systems (local CLI).",
    no_args_is_help=True,
)
sandbox_app = typer.Typer(help="Local harnessed sandbox commands (S2.3).")
app.add_typer(sandbox_app, name="sandbox")
console = Console()

DEFAULT_DB_PATH = str(Path.home() / ".tracelens" / "tracelens.db")
DEFAULT_BLOB_ROOT = str(Path.home() / ".tracelens" / "blobs")
DEFAULT_ENDPOINT = "http://127.0.0.1:9090"
OUT_OPTION = typer.Option(None, "--out", help="Output .esb path.")
ESB_ARGUMENT = typer.Argument(..., help="Bundle path.")
ENTRYPOINT_OPTION = typer.Option(..., "--entrypoint", help="Entrypoint module:function.")


def _schedule_browser_open(url: str) -> None:
    import threading
    import webbrowser

    threading.Timer(0.35, lambda: webbrowser.open(url)).start()


@app.command()
def ui(
    port: int = typer.Option(9090, "--port", help="Port to bind the local server to."),
    host: str = typer.Option("127.0.0.1", "--host", help="Host/interface to bind to."),
    db: str = typer.Option(DEFAULT_DB_PATH, "--db", help="SQLite database path."),
    blobs: str = typer.Option(DEFAULT_BLOB_ROOT, "--blobs", help="CAS blob storage root."),
    bundles: str = typer.Option(
        str(Path.home() / ".tracelens" / "bundles"),
        "--bundles",
        help="Execution Snapshot Bundle storage root.",
    ),
    no_open: bool = typer.Option(False, "--no-open", help="Do not attempt to open the browser."),
) -> None:
    """Boot the local TraceLens UI + API server."""
    import uvicorn
    from tracelens_server.app import create_app

    root_url = f"http://{host}:{port}"
    console.print(f"[bold cyan]TraceLens[/bold cyan] starting at [bold]{root_url}[/bold]")
    console.print(f"  UI:       [green]{root_url}/[/green]")
    console.print(f"  API root: [green]{root_url}/api/v2/meta[/green]")
    if not no_open:
        _schedule_browser_open(root_url)

    app_instance = create_app(db_path=db, blob_root=blobs, bundle_root=bundles)
    uvicorn.run(app_instance, host=host, port=port, log_level="info")


@app.command()
def freeze(
    trace_id: str = typer.Argument(..., help="Trace id to freeze."),
    project: str = typer.Option("default", "--project", help="Project id."),
    endpoint: str = typer.Option(DEFAULT_ENDPOINT, "--endpoint", help="TraceLens server endpoint."),
    redact: str = typer.Option(
        "standard", "--redact", help="Redaction profile: none|standard|strict."
    ),
    ttl_days: int | None = typer.Option(None, "--ttl-days", help="Optional bundle TTL in days."),
) -> None:
    """Freeze a trace into a signed replay-fidelity ESB."""
    import httpx

    payload = {"redaction_profile": redact, "ttl_days": ttl_days}
    url = f"{endpoint.rstrip('/')}/api/v2/projects/{project}/traces/{trace_id}/freeze"
    resp = httpx.post(url, json=payload, timeout=30.0)
    if resp.status_code >= 400:
        _print_api_error(resp)
        raise typer.Exit(code=1)
    data = resp.json()["data"]
    console.print(f"[green]Frozen[/green] {trace_id} -> {data['bundle_id']}")
    console.print(data["download_url"])


@app.command()
def pull(
    trace_id: str = typer.Argument(..., help="Trace id to freeze and download."),
    project: str = typer.Option("default", "--project", help="Project id."),
    endpoint: str = typer.Option(DEFAULT_ENDPOINT, "--endpoint", help="TraceLens server endpoint."),
    redact: str = typer.Option(
        "standard", "--redact", help="Redaction profile: none|standard|strict."
    ),
    out: Path | None = OUT_OPTION,
) -> None:
    """Freeze (if needed) and download an ESB."""
    import httpx

    freeze_url = f"{endpoint.rstrip('/')}/api/v2/projects/{project}/traces/{trace_id}/freeze"
    resp = httpx.post(
        freeze_url,
        json={"redaction_profile": redact, "ttl_days": None},
        timeout=30.0,
    )
    if resp.status_code >= 400:
        _print_api_error(resp)
        raise typer.Exit(code=1)
    data = resp.json()["data"]
    download_url = f"{endpoint.rstrip('/')}{data['download_url']}"
    bundle_resp = httpx.get(download_url, timeout=30.0)
    if bundle_resp.status_code >= 400:
        _print_api_error(bundle_resp)
        raise typer.Exit(code=1)
    out_path = out or Path(f"{trace_id}.esb")
    out_path.write_bytes(bundle_resp.content)
    console.print(f"[green]Downloaded[/green] {data['bundle_id']} -> {out_path}")


@sandbox_app.command("run")
def sandbox_run(
    esb: Path = ESB_ARGUMENT,
    entrypoint: str = ENTRYPOINT_OPTION,
) -> None:
    """Harnessed sandbox run lands in S2.3."""
    _ = (esb, entrypoint)
    console.print("[yellow]Harnessed sandbox run is planned for S2.3.[/yellow]")
    raise typer.Exit(code=2)


@sandbox_app.command("verify")
def sandbox_verify(
    esb: Path = ESB_ARGUMENT,
    entrypoint: str = ENTRYPOINT_OPTION,
) -> None:
    """Harnessed byte-match verification lands in S2.3."""
    _ = (esb, entrypoint)
    console.print("[yellow]Harnessed sandbox verify is planned for S2.3.[/yellow]")
    raise typer.Exit(code=2)


def _print_api_error(resp: object) -> None:
    try:
        payload = resp.json()
    except ValueError:
        console.print(f"[red]HTTP {resp.status_code}[/red] {resp.text[:500]}")
        return
    err = payload.get("error", {}) if isinstance(payload, dict) else {}
    fallback = "HTTP " + str(resp.status_code)
    console.print(f"[red]{err.get('code', fallback)}[/red] {err.get('message', '')}")


@app.command()
def doctor(
    endpoint: str = typer.Option(
        DEFAULT_ENDPOINT, "--endpoint", help="Server endpoint to probe (GET /api/v2/meta)."
    ),
    db: str = typer.Option(DEFAULT_DB_PATH, "--db", help="SQLite database path to check."),
) -> None:
    """Run environment sanity checks: server reachability, DB path writability,
    tracelens_core importability."""
    import httpx

    console.print("[bold cyan]TraceLens doctor[/bold cyan]")
    all_ok = True

    # 1. tracelens_core importable
    try:
        import tracelens_core  # noqa: F401

        console.print("  [green]OK[/green]  tracelens_core is importable")
    except ImportError as exc:
        all_ok = False
        console.print(f"  [red]FAIL[/red] tracelens_core is NOT importable: {exc}")

    # 2. db path writable
    db_path = Path(db)
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        probe = db_path.parent / ".tracelens_doctor_probe"
        probe.write_text("ok")
        probe.unlink()
        console.print(f"  [green]OK[/green]  db path is writable: {db_path}")
    except OSError as exc:
        all_ok = False
        console.print(f"  [red]FAIL[/red] db path is NOT writable: {db_path} ({exc})")

    # 3. server reachable
    try:
        resp = httpx.get(f"{endpoint.rstrip('/')}/api/v2/meta", timeout=2.0)
        if resp.status_code == 200:
            meta = resp.json().get("data", {})
            console.print(
                f"  [green]OK[/green]  server reachable at {endpoint} "
                f"(version={meta.get('version')}, tier={meta.get('tier')})"
            )
        else:
            all_ok = False
            console.print(
                f"  [red]FAIL[/red] server at {endpoint} responded with HTTP {resp.status_code}"
            )
    except httpx.HTTPError as exc:
        all_ok = False
        console.print(f"  [yellow]WARN[/yellow] server not reachable at {endpoint}: {exc}")

    if all_ok:
        console.print("\n[bold green]All checks passed.[/bold green]")
    else:
        console.print("\n[bold red]Some checks failed.[/bold red] See above for details.")
        raise typer.Exit(code=1)
