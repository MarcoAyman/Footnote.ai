"""Stateless ask over library documents: POST /ask and `footnote ask` (11.5, 7.1; P4-D). Stub.

Provider `auto` (providers.cli_provider): NVIDIA when the key is set and the probe passes, else Ollama; allowed only
here (library scope). Synchronous, nothing stored. `cli_ask(args) -> int` (args: question, provider, thinking, json)
prints the answer with its citations (or the full AskResponse with --json) and exits 0 answered/partial/refused,
1 failed; it is not defined until P4-D builds it, so `footnote ask` reports "not built yet".
"""

from __future__ import annotations

from fastapi import APIRouter

from footnote.api.errors import ApiError
from footnote.api.schemas import AskRequest, AskResponse
from footnote.types import ErrorCode

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest) -> AskResponse:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
