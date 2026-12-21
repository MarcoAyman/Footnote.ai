"""A chunked body over api.max_upload_bytes is 413 file_too_large on every route kind (plan 4.5).

FastAPI turns an exception raised while it parses a JSON or form body into a 400; the guard flags the overflow in
scope["state"] and answers 413 whatever the app tried to send afterwards.
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter, UploadFile
from fastapi.testclient import TestClient

from footnote.api.app import create_app

HOST = "127.0.0.1:8040"
CSRF = {"X-Footnote-Client": "1"}
CAP = 300  # the multipart envelope alone is about 130 bytes
BOUNDARY = "footnoteboundary"


@pytest.fixture
def client(make_settings):
    app = create_app(make_settings({"api": {"max_upload_bytes": CAP}}))
    r = APIRouter()

    @r.post("/json")
    async def json_route(body: dict):
        return {"keys": len(body)}

    @r.post("/sync-json")
    def sync_json_route(body: dict):
        return {"keys": len(body)}

    @r.post("/file")
    async def file_route(file: UploadFile):
        return {"n": len(await file.read())}

    app.include_router(r, prefix="/api/v1")
    return TestClient(app, base_url=f"http://{HOST}")


def chunked(payload: bytes, size: int = 40):
    """A generator body: httpx sends it with Transfer-Encoding: chunked and no Content-Length."""

    def gen():
        for i in range(0, len(payload), size):
            yield payload[i : i + size]

    return gen()


def multipart(data: bytes) -> bytes:
    return (
        (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{BOUNDARY}--\r\n".encode()
    )


def assert_413(resp):
    assert resp.status_code == 413, resp.text
    assert resp.json()["error"]["code"] == "file_too_large"
    assert resp.json()["error"]["request_id"] == resp.headers["x-request-id"]


@pytest.mark.parametrize("path", ["/api/v1/json", "/api/v1/sync-json"])
def test_chunked_json_over_cap_is_413(client, path):
    body = b'{"a": "' + b"x" * (CAP * 2) + b'"}'
    headers = {**CSRF, "Content-Type": "application/json"}
    assert_413(client.post(path, content=chunked(body), headers=headers))


def test_chunked_upload_over_cap_is_413(client):
    headers = {**CSRF, "Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}
    assert_413(
        client.post("/api/v1/file", content=chunked(multipart(b"%PDF-" + b"x" * CAP)), headers=headers)
    )


def test_chunked_bodies_within_cap_pass(client):
    headers = {**CSRF, "Content-Type": "application/json"}
    assert client.post("/api/v1/json", content=chunked(b'{"a": 1}', 3), headers=headers).json() == {"keys": 1}
    headers = {**CSRF, "Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}
    r = client.post("/api/v1/file", content=chunked(multipart(b"%PDF-1")), headers=headers)
    assert r.json() == {"n": 6}


def test_malformed_json_within_cap_stays_400(client):
    headers = {**CSRF, "Content-Type": "application/json"}
    r = client.post("/api/v1/json", content=chunked(b"{not json", 3), headers=headers)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_error"
