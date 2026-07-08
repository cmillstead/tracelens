"""TQL compiler/search acceptance. Spec: SPEC_5 §20."""

from __future__ import annotations

import datetime
import gzip
from importlib import resources

import aiosqlite
import pytest
from fastapi.testclient import TestClient
from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.app import create_app
from tracelens_server.search.compiler import TQLError, compile_tql
from tracelens_server.storage.extract import EnrichedEvent, extract_row
from tracelens_server.storage.sqlite import _EVENT_COLUMNS, SQLiteTraceStore, connect

from .helpers import make_event

_TQL_HOT_COLUMNS = {
    "finish_reason",
    "router_chosen",
    "validation_passed",
    "validation_validator",
    "retrieval_post_filter_count",
    "retrieval_threshold",
}


@pytest.fixture
async def store(tmp_path):
    conn = await connect(str(tmp_path / "tracelens.db"))
    yield SQLiteTraceStore(conn)
    await conn.close()


@pytest.fixture
def client(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "tracelens.db"),
        blob_root=str(tmp_path / "blobs"),
        sweep_interval_s=3600.0,
    )
    with TestClient(app) as c:
        yield c


def _post_events(client: TestClient, events: list[tlp_pb2.Event]) -> None:
    body = gzip.compress(tlp_pb2.EventBatch(events=events).SerializeToString())
    resp = client.post(
        "/v1/events",
        content=body,
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"},
    )
    assert resp.status_code in (200, 207)


def _workflow(
    trace_id: str,
    *,
    workflow: str = "demo",
    status: int = tlp_pb2.SUCCESS,
    tags: list[str] | None = None,
    started: datetime.datetime | None = None,
    model: str = "gpt-4o",
    cost_usd: float = 0.0,
    finish_reason: str = "stop",
    extra: list[tlp_pb2.Event] | None = None,
) -> list[tlp_pb2.Event]:
    started = started or datetime.datetime(2026, 7, 1, tzinfo=datetime.UTC)
    span = f"span-{trace_id}"
    events = [
        make_event(
            trace_id=trace_id,
            span_id=span,
            lamport=1,
            wall_time=started,
            body_type="workflow_start",
            workflow_name=workflow,
            tags=tags or [],
            env="test",
        ),
        make_event(
            trace_id=trace_id,
            span_id=f"model-{trace_id}",
            lamport=2,
            wall_time=started + datetime.timedelta(milliseconds=100),
            body_type="model_request",
            provider="openai",
        ),
        make_event(
            trace_id=trace_id,
            span_id=f"model-{trace_id}",
            lamport=3,
            wall_time=started + datetime.timedelta(milliseconds=200),
            body_type="model_response",
            model_snapshot=model,
            cost_usd=cost_usd,
            finish_reason=finish_reason,
        ),
    ]
    events.extend(extra or [])
    events.append(
        make_event(
            trace_id=trace_id,
            span_id=span,
            lamport=90,
            wall_time=started + datetime.timedelta(milliseconds=6000),
            body_type="workflow_end",
            status=status,
        )
    )
    return events


def _search(client: TestClient, tql: str) -> list[str]:
    resp = client.post("/api/v2/projects/proj-1/search", json={"tql": tql, "limit": 20})
    assert resp.status_code == 200, resp.text
    return [item["trace_id"] for item in resp.json()["data"]]


def test_compiler_coerces_values_and_parameterizes_like() -> None:
    compiled = compile_tql('duration_ms > 5s and workflow ~ "%checkout_"')

    assert "duration_ms > ?" in compiled.where_sql
    assert "LIKE ? ESCAPE" in compiled.where_sql
    assert compiled.params == (5000.0, "%\\%checkout\\_%")


def test_compiler_does_not_rewrite_operators_inside_quoted_values() -> None:
    compiled = compile_tql('workflow ~ "a = b" and status = failure')

    assert compiled.params == ("%a = b%", "ERROR")


def test_compiler_reports_unknown_field_position_and_suggestions() -> None:
    with pytest.raises(TQLError) as exc_info:
        compile_tql('workflo = "checkout"')

    exc = exc_info.value
    assert exc.code == "TLP-4004"
    assert exc.position == 0
    assert "workflow" in exc.suggestions


def test_spec_20_query_examples_supported_by_hot_columns(client: TestClient) -> None:
    now = datetime.datetime.now(datetime.UTC)
    _post_events(
        client,
        _workflow(
            "trc-failure-slow",
            workflow="checkout",
            status=tlp_pb2.ERROR,
            model="gpt-4o",
            cost_usd=1.25,
            started=now - datetime.timedelta(hours=1),
            extra=[
                make_event(
                    trace_id="trc-failure-slow",
                    span_id="router-a",
                    lamport=10,
                    body_type="router",
                    chosen="retry",
                ),
                make_event(
                    trace_id="trc-failure-slow",
                    span_id="validation-a",
                    lamport=11,
                    body_type="validation",
                    validator="llm_judge",
                    passed=False,
                ),
                make_event(
                    trace_id="trc-failure-slow",
                    span_id="retrieval-a",
                    lamport=12,
                    body_type="retrieval_end",
                    post_filter_count=0,
                ),
            ],
        ),
    )
    _post_events(
        client,
        _workflow(
            "trc-length",
            workflow="answer",
            model="claude-sonnet-4-5",
            cost_usd=0.1,
            finish_reason="length",
            tags=["hallucination_candidate"],
            started=now - datetime.timedelta(days=2),
        ),
    )

    assert _search(client, "duration_ms > 5s and status = failure") == ["trc-failure-slow"]
    assert _search(
        client, 'has(model_call, model in ("gpt-4o","claude-sonnet-4-5")) and cost_usd > $1'
    ) == ["trc-failure-slow"]
    assert _search(client, 'has(router, chosen != "default") and started > -24h') == [
        "trc-failure-slow"
    ]
    assert _search(client, "has(validation, passed = false)") == ["trc-failure-slow"]
    assert _search(client, "model_count > 0") == ["trc-failure-slow", "trc-length"]
    assert _search(client, "has(retrieval, post_filter_count = 0)") == ["trc-failure-slow"]
    assert _search(client, 'has(model_call, finish_reason = "length")') == ["trc-length"]
    assert _search(client, 'boundary = "router:default"') == ["trc-failure-slow"]
    assert _search(
        client,
        'tag = "hallucination_candidate" '
        'or has(validation, validator = "llm_judge" and passed = false)',
    ) == [
        "trc-failure-slow",
        "trc-length",
    ]


async def test_store_search_cursor_paginates_like_list_traces(store: SQLiteTraceStore) -> None:
    for idx in range(3):
        await store._conn.execute(
            "INSERT INTO traces (trace_id, project_id, started_at, status) "
            "VALUES (?, 'proj-1', ?, 'SUCCESS')",
            (f"trc-{idx}", f"2026-07-0{idx + 1}T00:00:00+00:00"),
        )
    await store._conn.commit()

    compiled = compile_tql('status = "SUCCESS"')
    page1 = await store.search("proj-1", compiled, cursor=None, limit=2)
    assert [item["trace_id"] for item in page1["items"]] == ["trc-2", "trc-1"]
    page2 = await store.search("proj-1", compiled, cursor=page1["cursor"], limit=2)
    assert [item["trace_id"] for item in page2["items"]] == ["trc-0"]


async def test_store_search_score_band_and_boundary_examples(store: SQLiteTraceStore) -> None:
    event = make_event(
        trace_id="trc-replayable",
        span_id="span-tool",
        body_type="step_start",
        boundary_id="tool:mcp.github.create_issue",
    )
    await store.insert_events(
        [
            EnrichedEvent(
                event=event,
                received_at=datetime.datetime.now(datetime.UTC).isoformat(),
            )
        ]
    )
    await store._conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at, score, band) "
        "VALUES ('trc-replayable', 'proj-1', '2026-07-01T00:00:00+00:00', 95, 'sound')"
    )
    await store._conn.commit()

    replayable = await store.search(
        "proj-1", compile_tql('score >= 90 and band = "sound"'), cursor=None, limit=10
    )
    boundary = await store.search(
        "proj-1",
        compile_tql('boundary = "tool:mcp.github.create_issue"'),
        cursor=None,
        limit=10,
    )

    assert [item["trace_id"] for item in replayable["items"]] == ["trc-replayable"]
    assert [item["trace_id"] for item in boundary["items"]] == ["trc-replayable"]


async def test_store_search_model_membership_handles_comma_lists(store: SQLiteTraceStore) -> None:
    await store._conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at, model_set) "
        "VALUES ('trc-models', 'proj-1', '2026-07-01T00:00:00+00:00', 'gpt-4o,claude')"
    )
    await store._conn.commit()

    by_model = await store.search("proj-1", compile_tql('model = "claude"'), cursor=None, limit=10)
    by_count = await store.search("proj-1", compile_tql("model_count > 1"), cursor=None, limit=10)

    assert [item["trace_id"] for item in by_model["items"]] == ["trc-models"]
    assert [item["trace_id"] for item in by_count["items"]] == ["trc-models"]


async def test_migration_backfills_tql_hot_columns_for_existing_events(tmp_path) -> None:
    db_path = tmp_path / "old.db"
    conn = await aiosqlite.connect(str(db_path))
    conn.row_factory = aiosqlite.Row
    migrations = resources.files("tracelens_server.storage.migrations.sqlite")
    for entry in sorted(migrations.iterdir(), key=lambda item: item.name):
        if not entry.name.endswith(".sql"):
            continue
        number = int(entry.name.split("_", 1)[0])
        if number > 4:
            continue
        await conn.executescript(entry.read_text(encoding="utf-8"))
    await conn.execute(
        "INSERT INTO meta (key, value) VALUES ('schema_version', '4') "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
    )

    event = make_event(
        trace_id="trc-old-validation",
        span_id="span-validation",
        body_type="validation",
        validator="llm_judge",
        passed=False,
    )
    row = extract_row(
        event, received_at=datetime.datetime.now(datetime.UTC).isoformat(), cost_usd_override=None
    )
    old_columns = [column for column in _EVENT_COLUMNS if column not in _TQL_HOT_COLUMNS]
    await conn.execute(
        f"INSERT INTO events ({', '.join(old_columns)}) "
        f"VALUES ({', '.join('?' for _ in old_columns)})",
        tuple(row[column] for column in old_columns),
    )
    await conn.execute(
        "INSERT INTO traces (trace_id, project_id, started_at) "
        "VALUES ('trc-old-validation', 'proj-1', '2026-07-01T00:00:00+00:00')"
    )
    await conn.commit()
    await conn.close()

    migrated = await connect(str(db_path))
    try:
        store = SQLiteTraceStore(migrated)
        page = await store.search(
            "proj-1",
            compile_tql('has(validation, validator = "llm_judge" and passed = false)'),
            cursor=None,
            limit=10,
        )
        assert [item["trace_id"] for item in page["items"]] == ["trc-old-validation"]
    finally:
        await migrated.close()


def test_search_api_distinguishes_parse_errors_from_empty_results(client: TestClient) -> None:
    empty = client.post("/api/v2/projects/proj-1/search", json={"tql": 'workflow = "missing"'})
    assert empty.status_code == 200
    assert empty.json()["data"] == []

    invalid = client.post("/api/v2/projects/proj-1/search", json={"tql": 'workflo = "missing"'})
    assert invalid.status_code == 400
    body = invalid.json()["error"]
    assert body["code"] == "TLP-4004"
    assert body["details"]["position"] == 0
    assert "workflow" in body["details"]["suggestions"]


def test_search_validate_endpoint(client: TestClient) -> None:
    ok = client.post("/api/v2/projects/proj-1/search/validate", json={"tql": 'status = "SUCCESS"'})
    assert ok.status_code == 200
    assert ok.json()["data"]["ok"] is True

    bad = client.post("/api/v2/projects/proj-1/search/validate", json={"tql": 'statuz = "SUCCESS"'})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "TLP-4004"


def test_injection_attempts_are_values_not_sql(client: TestClient) -> None:
    _post_events(client, _workflow("trc-safe", workflow="checkout a = b"))

    assert _search(client, 'workflow = "\'; DROP TABLE traces; --"') == []
    assert _search(client, 'workflow ~ "%"') == []
    assert _search(client, 'workflow ~ "_"') == []
    assert _search(client, 'workflow ~ "a = b"') == ["trc-safe"]
    assert _search(client, 'workflow ~ "check"') == ["trc-safe"]
