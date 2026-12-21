"""Unhandled exceptions: nothing escapes the app, and the message reaches no response, log or stderr (4.5).

Starlette's ServerErrorMiddleware sends the 500 and then re-raises, which makes uvicorn log the message and the
traceback. The app therefore ends in an outermost layer that swallows the exception after logging its type name.
"""

from __future__ import annotations

import asyncio
import logging

import httpx
import pytest
from fastapi import APIRouter
from pydantic import BaseModel

from footnote.api.app import create_app

CANARY = "CANARY-7f3a-document-text"
HOST = "127.0.0.1:8040"


class _Model(BaseModel):
    n: int


@pytest.fixture
def app(settings):
    app = create_app(settings)
    r = APIRouter()

    @r.get("/boom")
    def boom():
        raise RuntimeError(CANARY)

    @r.get("/pydantic")
    def pyd():
        _Model.model_validate({"n": CANARY})  # message carries input_value='CANARY…'

    @r.get("/chained")
    async def chained():
        try:
            raise ValueError(CANARY)
        except ValueError as exc:
            raise KeyError(CANARY) from exc

    app.include_router(r, prefix="/api/v1")
    return app


def _get(app, path: str) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=True)
        async with httpx.AsyncClient(transport=transport, base_url=f"http://{HOST}") as c:
            return await c.get(path)

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("path", "type_name"),
    [
        ("/api/v1/boom", "RuntimeError"),
        ("/api/v1/pydantic", "ValidationError"),
        ("/api/v1/chained", "KeyError"),
    ],
)
def test_nothing_escapes_and_canary_is_nowhere(app, caplog, capfd, path, type_name):
    caplog.set_level(logging.DEBUG)
    r = _get(app, path)  # raise_app_exceptions=True: an escaping exception fails here
    assert r.status_code == 500
    err = r.json()["error"]
    assert err["code"] == "internal_error"
    assert err["request_id"] == r.headers["x-request-id"] and len(err["request_id"]) == 32
    out, errout = capfd.readouterr()
    for text in (r.text, caplog.text, out, errout):
        assert CANARY not in text
    assert type_name in caplog.text
    assert err["request_id"] in caplog.text
    assert sum(1 for rec in caplog.records if rec.levelno >= logging.ERROR) == 1


def test_normal_requests_pass_through(app):
    r = _get(app, "/api/v1/health")
    assert r.status_code == 200 and r.headers["x-content-type-options"] == "nosniff"
