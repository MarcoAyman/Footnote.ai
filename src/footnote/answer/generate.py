"""Q7 generate: one schema-valid answer (P4-B).

The answer schema is small, so it is validated here by a minimal JSON-schema walker (type, enum, required,
additionalProperties, items, min/maxLength, min/maxItems, minimum, pattern) instead of a jsonschema dependency. Error
codes are closed strings with a JSON path (`missing:sentences`, `enum:status`, `pattern:citations.0.source`,
`cite_missing:3`): they go into the repair prompt and never carry reply text.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from footnote.llm.client import ChatResult, LLMClient, ProviderError
from footnote.llm.fallback import Target
from footnote.llm.profiles import get_profile
from footnote.retrieve.model import FallbackHop, ModelAnswer, QueryFailure
from footnote.settings import Settings, get_settings
from footnote.types import ErrorCode, ProviderReason


@dataclass
class Generation:
    target: Target  # the target that answered
    answer: ModelAnswer | None  # None -> schema_failed (turn failed)
    raw: str | None  # content of the last call (the repair reply when repaired)
    reasoning: str | None  # reasoning of every call, joined; kept apart, never re-sent
    repaired: bool
    chats: list[ChatResult] = field(default_factory=list)  # first call (+ repair call)
    fallback: list[FallbackHop] = field(default_factory=list)
    body: dict[str, Any] | None = None  # kwargs actually sent on the answering target
    errors: list[str] = field(default_factory=list)  # schema error codes of the last reply ([] when valid)
    format_dropped: bool = False  # the target answered 400 to response_format: prompt-only JSON


# --- parse + validate ----------------------------------------------------------------------------

_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*\n?(.*?)```", re.DOTALL)
_JSON_TYPES: dict[str, Callable[[Any], bool]] = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: (
        (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer())
    ),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def _extract_json(content: str) -> Any:
    """The JSON object in a reply: a ```json fence wins; else the first `{...}` value (text after it ignored)."""
    text = content.strip()
    m = _FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()
    start = text.find("{")
    if start < 0:
        raise ValueError
    obj, _end = json.JSONDecoder().raw_decode(text, start)
    return obj


def _validate(value: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    """Append error codes for `value` against the supported subset of JSON schema."""
    where = path or "$"
    types = schema.get("type")
    if types is not None:
        allowed = [types] if isinstance(types, str) else list(types)
        if not any(_JSON_TYPES[t](value) for t in allowed):
            errors.append(f"type:{where}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"enum:{where}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"min_length:{where}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"max_length:{where}")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errors.append(f"pattern:{where}")
    number = isinstance(value, int | float) and not isinstance(value, bool)
    if number and "minimum" in schema and value < schema["minimum"]:
        errors.append(f"minimum:{where}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"min_items:{where}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"max_items:{where}")
        items = schema.get("items")
        if isinstance(items, dict):
            for i, item in enumerate(value):
                _validate(item, items, f"{path}.{i}" if path else str(i), errors)
    if isinstance(value, dict):
        props: dict[str, Any] = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"missing:{path + '.' if path else ''}{key}")
        if schema.get("additionalProperties") is False:
            for key in sorted(value):
                if key not in props:
                    errors.append(f"extra:{path + '.' if path else ''}{key}")
        for key, sub in props.items():
            if key in value:
                _validate(value[key], sub, f"{path}.{key}" if path else key, errors)


def _cross_field(obj: dict[str, Any]) -> list[str]:
    """Rules the schema cannot say: unique citation n; every cite names a citation; not_covered is empty."""
    errors: list[str] = []
    ns = [c["n"] for c in obj["citations"]]
    for n in sorted({n for n in ns if ns.count(n) > 1}):
        errors.append(f"duplicate_n:{int(n)}")
    known = set(ns)
    for s in obj["sentences"]:
        for n in s["cites"]:
            if n not in known:
                errors.append(f"cite_missing:{int(n)}")
    if obj["status"] == "not_covered" and obj["sentences"]:
        errors.append("not_covered_with_sentences")
    return errors


def parse_answer(content: str, schema: dict[str, Any]) -> tuple[ModelAnswer | None, list[str]]:
    """Strip a ```json fence if present, json.loads, validate against the schema (jsonschema-free: the schema is
    small; check required keys, enums, types, the S<k> pattern) and cross-field rules: every sentence cite n exists
    in citations; not_covered has no sentences. -> (answer, error codes)."""
    try:
        obj = _extract_json(content)
    except ValueError:
        return None, ["json_invalid"]
    errors: list[str] = []
    _validate(obj, schema, "", errors)
    if errors:
        return None, errors
    errors = _cross_field(obj)
    if errors:
        return None, errors
    try:
        return ModelAnswer.model_validate(obj), []
    except ValidationError:
        return None, ["model_invalid"]


# --- generate ------------------------------------------------------------------------------------

_MODEL_REASONS = frozenset(
    {ProviderReason.RETIRED, ProviderReason.MODEL_MISSING, ProviderReason.DIGEST_MISMATCH}
)


def _failure(exc: ProviderError | None) -> QueryFailure:
    if exc is not None and exc.reason in _MODEL_REASONS:
        return QueryFailure(ErrorCode.MODEL_UNAVAILABLE)
    return QueryFailure(ErrorCode.PROVIDER_UNAVAILABLE)


def _format_refused(exc: ProviderError, kwargs: dict[str, Any]) -> bool:
    return (
        exc.reason is ProviderReason.BAD_REQUEST
        and exc.status == 400
        and kwargs.get("response_format") is not None
    )


def _join(parts: list[str | None]) -> str | None:
    kept = [p for p in parts if p]
    return "\n\n".join(kept) if kept else None


def generate(
    targets: list[Target],
    build: Callable[[Target], dict[str, Any]],
    *,
    schema: dict[str, Any],
    repair_template: str,
    repair_calls: int,
    settings: Settings | None = None,
) -> Generation:
    """llm.fallback.run_with_fallback(targets, build) (product: cloud -> local; eval: one pinned target). `build`
    re-runs Q5/Q6 for the target's window and returns LLMClient.chat kwargs (messages, thinking, response_format,
    max_tokens). Invalid JSON -> one repair call on the same target (messages + assistant raw + `repair`), then
    give up (answer None). ProviderError after all targets -> QueryFailure(provider_unavailable|model_unavailable).
    A 400 bad_request on response_format is retried once without it (prompt-only JSON).

    The walk mirrors `run_with_fallback` (same hop records) with the 400 retry inside one target, so a target that
    rejects the schema parameter is not skipped. A provider error during the repair call ends the turn as a schema
    failure (the target did answer, the reply was not valid)."""
    s = settings or get_settings()
    hops: list[FallbackHop] = []
    last: ProviderError | None = None
    for i, target in enumerate(targets):
        client = LLMClient(get_profile(target.provider, s), settings=s)
        kwargs = dict(build(target))
        dropped = False
        try:
            try:
                chat = client.chat(model=target.model, **kwargs)
            except ProviderError as exc:
                if not _format_refused(exc, kwargs):
                    raise
                kwargs = {k: v for k, v in kwargs.items() if k != "response_format"}
                dropped = True
                chat = client.chat(model=target.model, **kwargs)
        except ProviderError as exc:
            last = exc
            if i + 1 < len(targets):
                nxt = targets[i + 1]
                hops.append(
                    FallbackHop(
                        from_provider=target.provider,
                        from_model=target.model,
                        to_provider=nxt.provider,
                        to_model=nxt.model,
                        reason=exc.reason,
                    )
                )
            continue
        return _finish(client, target, kwargs, chat, hops, dropped, schema, repair_template, repair_calls)
    raise _failure(last)


def _finish(
    client: LLMClient,
    target: Target,
    kwargs: dict[str, Any],
    chat: ChatResult,
    hops: list[FallbackHop],
    dropped: bool,
    schema: dict[str, Any],
    repair_template: str,
    repair_calls: int,
) -> Generation:
    """Parse the first reply; on schema errors run up to `repair_calls` repair calls on the same target."""
    chats = [chat]
    answer, errors = parse_answer(chat.content, schema)
    messages = list(kwargs.get("messages", []))
    repairs = 0
    while answer is None and repairs < repair_calls:
        repairs += 1
        messages = [
            *messages,
            {"role": "assistant", "content": chats[-1].content},
            {"role": "user", "content": repair_template.format(errors=", ".join(errors)).rstrip("\n")},
        ]
        try:
            chats.append(client.chat(model=target.model, **{**kwargs, "messages": messages}))
        except ProviderError:
            break
        answer, errors = parse_answer(chats[-1].content, schema)
    return Generation(
        target=target,
        answer=answer,
        raw=chats[-1].content,
        reasoning=_join([c.reasoning for c in chats]),
        repaired=answer is not None and len(chats) > 1,
        chats=chats,
        fallback=hops,
        body={"model": target.model, **kwargs},
        errors=errors,
        format_dropped=dropped,
    )
