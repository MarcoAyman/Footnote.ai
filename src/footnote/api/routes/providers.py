"""GET /providers, POST /providers/probe (7.2, 11.5; P4-D).

GET serves the light probe (llm.probe; never loads a model); POST runs the full one-token probe.
"""

from __future__ import annotations

from fastapi import APIRouter

from footnote.api.schemas import ProvidersResponse
from footnote.llm import probe
from footnote.settings import get_settings

router = APIRouter(tags=["providers"])


@router.get("/providers", response_model=ProvidersResponse)
def get_providers() -> ProvidersResponse:
    got = probe.probe_light(get_settings())
    return ProvidersResponse(providers={p.value: st for p, st in got.items()})


@router.post("/providers/probe", response_model=ProvidersResponse)
def probe_providers() -> ProvidersResponse:
    got = probe.probe_full(get_settings())
    return ProvidersResponse(providers={p.value: st for p, st in got.items()})
