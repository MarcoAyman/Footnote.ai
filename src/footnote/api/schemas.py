"""Response models the skeleton routes need. More arrive with the P4 routes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from footnote.types import ErrorCode, ProviderStatus


class ErrorBody(BaseModel):
    code: ErrorCode
    message: str
    request_id: str
    details: list[dict] | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    git_sha: str | None
    db: Literal["ok", "down", "not_built"]
    providers: dict[str, ProviderStatus]
    embedder: Literal["ok", "missing", "unknown"]
    bm25_build_ms: int | None = None
