"""GET /api/v1/health: never raises, never loads a model, works with the DB and providers absent."""

from __future__ import annotations

from fastapi import APIRouter

from footnote.api import deps
from footnote.api.schemas import HealthResponse
from footnote.runs.record import git_sha

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    s = deps.get_settings_dep()
    db = deps.db_status()
    providers = deps.provider_statuses()
    sha, _ = git_sha()
    degraded = db == "down" or (bool(providers) and not any(p.available for p in providers.values()))
    return HealthResponse(
        status="degraded" if degraded else "ok",
        version=s.api.version,
        git_sha=sha,
        db=db,  # type: ignore[arg-type]
        providers=providers,
        embedder="unknown",
        bm25_build_ms=None,
    )
