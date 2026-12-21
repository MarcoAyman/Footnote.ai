"""Stateless ask over library documents: POST /ask and `footnote ask` (11.5, 7.1; P4-D).

Provider `auto` (llm.probe.resolve_cli_provider): NVIDIA when the key is set and the probe passes, else Ollama;
allowed only here (library scope). Synchronous, nothing stored. `cli_ask(args) -> int` (args: question, provider,
thinking, json) prints the answer with its citations (or the full AskResponse with --json) and exits 0 on
answered/partial/refused, 1 on failed.
"""

from __future__ import annotations

import sys
import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter

from footnote.api import turns_runner
from footnote.api.errors import ApiError
from footnote.api.schemas import AskRequest, AskResponse
from footnote.retrieve.model import QueryRequest, QueryResult
from footnote.settings import Settings, get_settings
from footnote.types import ErrorCode, ProviderChoice, TurnStatus, parse_provider_choice, utc_now_iso

router = APIRouter(tags=["ask"])


def run_ask(
    question: str,
    *,
    document_ids: list[uuid.UUID] | None,
    provider: ProviderChoice | None,
    thinking: bool,
    settings: Settings,
) -> AskResponse:
    """One stateless query over the library (no rows written); shared by the route and the CLI."""
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import connection
    from footnote.llm.probe import resolve_cli_provider

    choice = provider or ProviderChoice(settings.providers.cli_provider)
    prov = resolve_cli_provider(choice, settings)
    req = QueryRequest(question=question, provider=prov, thinking=thinking, document_ids=document_ids)
    keys = get_key_manager()
    with connection() as conn:
        res = turns_runner.run_query(req, conn=conn, keys=keys, settings=settings)
    if res.error_code is ErrorCode.NO_DOCUMENTS:
        raise ApiError(ErrorCode.NO_DOCUMENTS)
    return as_ask_response(res, question, thinking)


def as_ask_response(res: QueryResult, question: str, thinking: bool) -> AskResponse:
    row = SimpleNamespace(
        id=None,
        session_id=None,
        seq=None,
        status=res.status,
        refusal_reason=res.refusal_reason,
        question=question,
        rewrite=res.query if res.query != question else None,
        answer=res.answer,
        citations=[c.model_dump(mode="json") for c in res.citations],
        provider=res.provider,
        model=res.model,
        fallback={"hops": [h.model_dump(mode="json") for h in res.fallback]} if res.fallback else None,
        think=thinking,
        latency_ms=res.latency_ms,
        error_code=res.error_code.value if res.error_code else None,
        created_at=None,
    )
    turn = turns_runner.turn_from(row, res.stages, None, created_at=utc_now_iso())
    return AskResponse(**turn.model_dump())


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest) -> AskResponse:
    return run_ask(
        body.question,
        document_ids=body.document_ids,
        provider=body.provider,
        thinking=body.thinking,
        settings=get_settings(),
    )


def cli_ask(args: Any) -> int:
    """`footnote ask "..."`: prints the answer with its citations; exit 1 only when the query failed."""
    s = get_settings()
    choice = parse_provider_choice(args.provider) if getattr(args, "provider", None) else None
    try:
        out = run_ask(
            args.question, document_ids=None, provider=choice, thinking=bool(args.thinking), settings=s
        )
    except ApiError as exc:
        print(f"error: {exc.code.value}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(out.model_dump_json(indent=2))
    else:
        print(out.answer or "")
        for c in out.citations:
            print(f'[{c.n}] {c.file}, {c.anchor}, p. {c.page}: "{c.quote}"')
        if out.unbacked:
            print("\nNot from your documents:")
            for u in out.unbacked:
                print(f"- {u}")
        label = out.outcome.value if out.outcome else out.status.value
        print(
            f"\n[{label}; {out.provider.value if out.provider else '-'} {out.model or ''}; {out.timings_ms.get('total', 0)} ms]",
            file=sys.stderr,
        )
        if out.error:
            print(f"error: {out.error.code}", file=sys.stderr)
    return 1 if out.status is TurnStatus.FAILED else 0
