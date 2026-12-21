"""LocalGuard + error envelope (plan 4.5): Host, Origin, CSRF header, no-store, body size, canary logs."""

from __future__ import annotations

import logging

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from footnote.api.app import create_app
from footnote.api.errors import MESSAGES, ApiError
from footnote.api.security import check_pdf_head
from footnote.types import ErrorCode

HOST = "127.0.0.1:8040"
CSRF = {"X-Footnote-Client": "1"}


@pytest.fixture
def client(settings):
    app = create_app(settings)
    r = APIRouter()

    @r.post("/echo")
    async def echo(body: dict):
        return body

    @r.delete("/thing")
    def delete_thing():
        return {"ok": True}

    @r.get("/boom")
    def boom():
        raise RuntimeError("CANARY-secret-text")

    @r.get("/forbidden")
    def forbidden():
        raise ApiError(ErrorCode.NO_DOCUMENTS)

    @r.get("/pages/1")
    def pages():
        return {}

    @r.post("/upload")
    async def upload(request: __import__("starlette.requests", fromlist=["Request"]).Request):
        return {"n": len(await request.body())}

    app.include_router(r, prefix="/api/v1")
    return TestClient(app, base_url=f"http://{HOST}", raise_server_exceptions=False)


def test_health_from_allowed_host(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["db"] in {"ok", "down", "not_built"} and "version" in body
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert len(r.headers["x-request-id"]) == 32


def test_bad_host_400(client):
    r = client.get("/api/v1/health", headers={"Host": "evil.example"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "forbidden"


def test_foreign_origin_403(client):
    r = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"


def test_allowed_origin_ok(client):
    assert client.get("/api/v1/health", headers={"Origin": "http://localhost:5184"}).status_code == 200


@pytest.mark.parametrize("method", ["POST", "DELETE", "PUT", "PATCH"])
def test_missing_csrf_header_403(client, method):
    r = client.request(method, "/api/v1/thing", json={})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"


def test_wrong_csrf_value_403(client):
    assert client.delete("/api/v1/thing", headers={"X-Footnote-Client": "0"}).status_code == 403


def test_csrf_header_passes(client):
    assert client.delete("/api/v1/thing", headers=CSRF).json() == {"ok": True}
    assert client.post("/api/v1/echo", json={"a": 1}, headers=CSRF).json() == {"a": 1}


def test_no_cors_headers(client):
    r = client.get("/api/v1/health", headers={"Origin": "http://localhost:5184"})
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("marker", ["/pages", "/chunks", "/turns", "/memory", "/trace"])
def test_no_store_markers(client, settings, marker):
    assert marker in settings.api.no_store_markers
    r = client.get(f"/api/v1{marker}/x")
    assert r.headers["cache-control"] == "no-store"


def test_no_store_absent_on_health(client):
    assert "cache-control" not in client.get("/api/v1/health").headers


def test_oversize_content_length_413(client, make_settings):
    s = make_settings({"api": {"max_upload_bytes": 100}})
    c = TestClient(create_app(s), base_url=f"http://{HOST}")
    r = c.post("/api/v1/upload", content=b"x" * 101, headers=CSRF)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"


def test_oversize_streamed_body_413(make_settings):
    s = make_settings({"api": {"max_upload_bytes": 100}})
    app = create_app(s)
    r = APIRouter()

    @r.post("/upload")
    async def upload(request: __import__("starlette.requests", fromlist=["Request"]).Request):
        return {"n": len(await request.body())}

    app.include_router(r, prefix="/api/v1")
    c = TestClient(app, base_url=f"http://{HOST}")

    def chunks():
        for _ in range(5):
            yield b"x" * 60

    resp = c.post("/api/v1/upload", content=chunks(), headers=CSRF)  # chunked: no Content-Length
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "file_too_large"


def test_body_within_limit_ok(client):
    assert client.post("/api/v1/upload", content=b"x" * 1000, headers=CSRF).json() == {"n": 1000}


def test_check_pdf_head(settings):
    check_pdf_head(b"%PDF-1.7 rest", settings)
    with pytest.raises(ApiError) as e:
        check_pdf_head(b"PK\x03\x04", settings)
    assert e.value.status == 415 and e.value.code is ErrorCode.UNSUPPORTED_MEDIA_TYPE


def test_exception_message_never_leaks(client, caplog):
    caplog.set_level(logging.DEBUG)
    r = client.get("/api/v1/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "CANARY" not in r.text
    assert "CANARY" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_envelope_shape(client):
    r = client.get("/api/v1/forbidden")
    assert r.status_code == 409
    err = r.json()["error"]
    assert set(err) == {"code", "message", "request_id"}
    assert err["code"] == "no_documents"
    assert err["message"] == MESSAGES[ErrorCode.NO_DOCUMENTS]
    assert err["request_id"] == r.headers["x-request-id"]


def test_validation_error_422_without_values(client):
    r = client.post("/api/v1/echo", json=["SECRET-VALUE"], headers=CSRF)
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_error"
    assert all(set(d) == {"loc", "type"} for d in body["details"])
    assert "SECRET-VALUE" not in r.text


def test_bad_json_400(client):
    r = client.post(
        "/api/v1/echo", content=b"{not json", headers={**CSRF, "Content-Type": "application/json"}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "validation_error"


def test_unknown_route_404_and_405(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.request("DELETE", "/api/v1/health", headers=CSRF)
    assert r.status_code == 405 and r.json()["error"]["code"] == "validation_error"


def test_apierror_rejects_unlisted_status():
    with pytest.raises(ValueError):
        ApiError(ErrorCode.NOT_FOUND, status=418)
    assert ApiError(ErrorCode.FORBIDDEN, status=400).status == 400
