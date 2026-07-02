"""PUT/HEAD /v1/blobs/{sha256}, GET /api/v2/blobs/{sha256}. Spec: SPEC_4 §12, §14."""

from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient
from tracelens_server.app import create_app


@pytest.fixture
def client(tmp_path):
    db_path = str(tmp_path / "tracelens.db")
    blob_root = str(tmp_path / "blobs")
    app = create_app(db_path=db_path, blob_root=blob_root)
    with TestClient(app) as c:
        yield c


def test_blob_put_head_get_round_trip(client):
    content = b"hello tracelens blob" * 100
    digest_hex = hashlib.sha256(content).hexdigest()

    put_resp = client.put(f"/v1/blobs/{digest_hex}", content=content)
    assert put_resp.status_code == 200

    head_resp = client.head(f"/v1/blobs/{digest_hex}")
    assert head_resp.status_code == 200

    get_resp = client.get(f"/api/v2/blobs/{digest_hex}")
    assert get_resp.status_code == 200
    assert get_resp.content == content


def test_blob_head_404_for_unknown_digest(client):
    fake_digest = hashlib.sha256(b"never uploaded").hexdigest()
    resp = client.head(f"/v1/blobs/{fake_digest}")
    assert resp.status_code == 404


def test_blob_get_404_for_unknown_digest(client):
    fake_digest = hashlib.sha256(b"never uploaded").hexdigest()
    resp = client.get(f"/api/v2/blobs/{fake_digest}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "TLP-4040"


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
