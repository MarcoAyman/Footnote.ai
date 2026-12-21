"""Q7 generate: one schema-valid answer (P4-B). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from footnote.llm.client import ChatResult
from footnote.llm.fallback import Target
from footnote.retrieve.model import FallbackHop, ModelAnswer


@dataclass
class Generation:
    target: Target  # the target that answered
    answer: ModelAnswer | None  # None -> schema_failed (turn failed)
    raw: str | None
    reasoning: str | None
    repaired: bool
    chats: list[ChatResult] = field(default_factory=list)  # first call (+ repair call)
    fallback: list[FallbackHop] = field(default_factory=list)
    body: dict[str, Any] | None = None  # kwargs actually sent on the answering target


def parse_answer(content: str, schema: dict[str, Any]) -> tuple[ModelAnswer | None, list[str]]:
    """Strip a ```json fence if present, json.loads, validate against the schema (jsonschema-free: the schema is
    small; check required keys, enums, types, the S<k> pattern) and cross-field rules: every sentence cite n exists
    in citations; not_covered has no sentences. -> (answer, error codes)."""
    raise NotImplementedError("P4-B")


def generate(
    targets: list[Target],
    build: Callable[[Target], dict[str, Any]],
    *,
    schema: dict[str, Any],
    repair_template: str,
    repair_calls: int,
) -> Generation:
    """llm.fallback.run_with_fallback(targets, build) (product: cloud -> local; eval: one pinned target). `build`
    re-runs Q5/Q6 for the target's window and returns LLMClient.chat kwargs (messages, thinking, response_format,
    max_tokens). Invalid JSON -> one repair call on the same target (messages + assistant raw + `repair`), then
    give up (answer None). ProviderError after all targets -> QueryFailure(provider_unavailable|model_unavailable).
    A 400 bad_request on response_format is retried once without it (prompt-only JSON)."""
    raise NotImplementedError("P4-B")
