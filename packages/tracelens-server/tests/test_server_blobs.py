"""PUT/HEAD /v1/blobs/{sha256}, GET /api/v2/projects/{p}/blobs/{sha256}.
Spec: SPEC_4 §12, §14; A-R2.2 (C3 fix: blob reads are project-scoped)."""

from __future__ import annotations

import datetime
import hashlib

import pytest
from fastapi.testclient import TestClient
from tracelens_server.app import create_app
from tracelens_server.storage.extract import EnrichedEvent

from .helpers import make_event


@pytest.fixture
def client(tmp_path):
    db_path = str(tmp_path / "tracelens.db")
    blob_root = str(tmp_path / "blobs")
    app = create_app(db_path=db_path, blob_root=blob_root)
    with TestClient(app) as c:
        yield c


def _reference_digest_in_project(app, project: str, digest_hex: str) -> None:
    """Insert an event into `project` whose body carries a Value.blob.digest
    matching `digest_hex` -- the access-control fact
    `project_references_digest` checks."""
    import asyncio

    async def _insert() -> None:
        event = make_event(project_id=project, lamport=1, body_type="model_request")
        event.model_request.call.input.blob.digest = bytes.fromhex(digest_hex)
        event.model_request.call.input.blob.size_bytes = 1
        store = app.state.store
        await store.insert_events(
            [
                EnrichedEvent(
                    event=event, received_at=datetime.datetime.now(datetime.UTC).isoformat()
                )
            ]
        )

    asyncio.run(_insert())


def test_blob_put_head_get_round_trip(client):
    content = b"hello tracelens blob" * 100
    digest_hex = hashlib.sha256(content).hexdigest()

    put_resp = client.put(f"/v1/blobs/{digest_hex}", content=content)
    assert put_resp.status_code == 200

    head_resp = client.head(f"/v1/blobs/{digest_hex}")
    assert head_resp.status_code == 200

    # A-R2.2: reading now requires the digest be referenced from an event in
    # the requesting project -- reference it in "proj-a" before reading.
    _reference_digest_in_project(client.app, "proj-a", digest_hex)

    get_resp = client.get(f"/api/v2/projects/proj-a/blobs/{digest_hex}")
    assert get_resp.status_code == 200
    assert get_resp.content == content


def test_blob_head_404_for_unknown_digest(client):
    fake_digest = hashlib.sha256(b"never uploaded").hexdigest()
    resp = client.head(f"/v1/blobs/{fake_digest}")
    assert resp.status_code == 404


def test_blob_get_404_for_unknown_digest(client):
    fake_digest = hashlib.sha256(b"never uploaded").hexdigest()
    resp = client.get(f"/api/v2/projects/proj-a/blobs/{fake_digest}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "TLP-4040"


def test_blob_get_404_when_uploaded_but_not_referenced_by_any_project(client):
    # A-R2.2: existing in CAS is necessary but not sufficient for a read.
    content = b"uploaded but never referenced by any event"
    digest_hex = hashlib.sha256(content).hexdigest()

    put_resp = client.put(f"/v1/blobs/{digest_hex}", content=content)
    assert put_resp.status_code == 200

    resp = client.get(f"/api/v2/projects/proj-a/blobs/{digest_hex}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "TLP-4040"


def test_blob_get_404_for_cross_tenant_read_key_regression(client):
    """The key A-R2.2 regression test: the SAME digest, uploaded once and
    referenced only by project A's events, must 404 when queried under
    project B -- a leaked digest must not be a globally readable capability."""
    content = b"project A's secret trace payload" * 10
    digest_hex = hashlib.sha256(content).hexdigest()

    put_resp = client.put(f"/v1/blobs/{digest_hex}", content=content)
    assert put_resp.status_code == 200

    _reference_digest_in_project(client.app, "proj-a", digest_hex)

    # Project A (which referenced it) can read it.
    resp_a = client.get(f"/api/v2/projects/proj-a/blobs/{digest_hex}")
    assert resp_a.status_code == 200
    assert resp_a.content == content

    # Project B (which never referenced it) cannot -- even though the exact
    # same digest exists in the (globally deduplicated) CAS.
    resp_b = client.get(f"/api/v2/projects/proj-b/blobs/{digest_hex}")
    assert resp_b.status_code == 404
    assert resp_b.json()["error"]["code"] == "TLP-4040"


def test_blob_put_wrong_digest_returns_400_tlp_4005(client):
    content = b"actual content"
    wrong_digest = hashlib.sha256(b"different content").hexdigest()

    resp = client.put(f"/v1/blobs/{wrong_digest}", content=content)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "TLP-4005"


def test_blob_put_idempotent_on_resend(client):
    content = b"idempotent blob content" * 50
    digest_hex = hashlib.sha256(content).hexdigest()

    resp1 = client.put(f"/v1/blobs/{digest_hex}", content=content)
    resp2 = client.put(f"/v1/blobs/{digest_hex}", content=content)
    assert resp1.status_code == 200
    assert resp2.status_code == 200
