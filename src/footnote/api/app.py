"""App factory and the `serve` / `api openapi` CLI targets (plan 11.5, 4.5)."""

from __future__ import annotations

import argparse
import ipaddress
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from footnote.api import turns_runner
from footnote.api.errors import install_error_handlers
from footnote.api.routes import ask, chunks, documents, health, library, pages, providers, sessions, turns
from footnote.api.security import LocalGuard
from footnote.runs.canonical import write_json
from footnote.settings import Settings, get_settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        turns_runner.on_startup(s)  # recover interrupted turns, start the BM25 build (P4-D)
        try:
            yield
        finally:
            turns_runner.on_shutdown()

    app = FastAPI(
        lifespan=lifespan,
        title="Footnote.ai API",
        version=s.api.version,
        docs_url=None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    app.state.settings = s
    install_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(library.router, prefix=API_PREFIX)
    app.include_router(documents.router, prefix=API_PREFIX)
    for r in (providers, sessions, turns, ask, chunks, pages):
        app.include_router(r.router, prefix=API_PREFIX)
    dist = s.resolve(s.paths.web_dist_dir)
    if dist.is_dir():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    # Outermost: every request, including static files and 404s, passes the guard. No CORS middleware.
    app.add_middleware(LocalGuard, settings=s)
    return app


def _factory() -> FastAPI:
    return create_app()


def cli_serve(args: argparse.Namespace) -> int:
    import uvicorn

    s = get_settings()
    host = s.api.host
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not loopback:
        print("refusing to bind a non-loopback host", file=sys.stderr)
        return 1
    uvicorn.run(
        "footnote.api.app:_factory", factory=True, host=host, port=s.api.port, workers=1, log_level="info"
    )
    return 0


def cli_openapi(args: argparse.Namespace) -> int:
    out = Path(args.out)
    write_json(out, create_app().openapi())
    print(f"wrote {out}")
    return 0
