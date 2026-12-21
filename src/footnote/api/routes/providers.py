"""GET /providers, POST /providers/probe (7.2, 11.5; P4-D). Stub: paths and models fixed by the P4 spine.

GET serves the light probe (llm.probe; never loads a model); POST runs the full one-token probe.
"""

from __future__ import annotations

from fastapi import APIRouter

from footnote.api.errors import ApiError
from footnote.api.schemas import ProvidersResponse
from footnote.types import ErrorCode

router = APIRouter(tags=["providers"])


@router.get("/providers", response_model=ProvidersResponse)
def get_providers() -> ProvidersResponse:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.post("/providers/probe", response_model=ProvidersResponse)
def probe_providers() -> ProvidersResponse:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
