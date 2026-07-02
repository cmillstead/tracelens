"""TraceLens CLI. Spec: SPEC_6 §22 (CLI); docs/MILESTONE.md S1.4 item
"`tracelens ui` CLI entry boots the server (no UI bundle yet — API only)".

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
console = Console()

DEFAULT_DB_PATH = str(Path.home() / ".tracelens" / "tracelens.db")
DEFAULT_BLOB_ROOT = str(Path.home() / ".tracelens" / "blobs")
DEFAULT_ENDPOINT = "http://127.0.0.1:9090"


@app.command()
def ui(
    port: int = typer.Option(9090, "--port", help="Port to bind the local server to."),
    host: str = typer.Option("127.0.0.1", "--host", help="Host/interface to bind to."),
    db: str = typer.Option(DEFAULT_DB_PATH, "--db", help="SQLite database path."),
    blobs: str = typer.Option(DEFAULT_BLOB_ROOT, "--blobs", help="CAS blob storage root."),
    no_open: bool = typer.Option(
        False, "--no-open", help="Do not attempt to open a browser (no UI bundle ships yet)."
    ),
) -> None:
    """Boot the local TraceLens server (API only — no UI bundle yet; ships in S1.5)."""
    import uvicorn
    from tracelens_server.app import create_app

    _ = no_open  # accepted for forward-compat; there is no UI bundle to open yet (S1.5)

    root_url = f"http://{host}:{port}"
    console.print(
        f"[bold cyan]TraceLens[/bold cyan] API server starting at [bold]{root_url}[/bold]"
    )
    console.print(f"  API root: [green]{root_url}/api/v2/meta[/green]")
    console.print(
        "  [yellow]Note:[/yellow] no UI bundle exists yet — this milestone (S1.4) ships the "
        "API server only. The Timeline UI ships in S1.5; until then, use the REST/WS API "
        "directly or `tracelens doctor` to sanity-check your setup."
    )

    app_instance = create_app(db_path=db, blob_root=blobs)
    uvicorn.run(app_instance, host=host, port=port, log_level="info")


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
