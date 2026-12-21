"""Q2 scope + the code-level law check (P4-A). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from footnote.retrieve.model import LawCheck, QueryAnchors, RefusalDecision, Scope


def resolve_scope(
    conn: Any, *, session_id: uuid.UUID | None, document_ids: Sequence[uuid.UUID] | None, keys: Any
) -> Scope:
    """Session: its attached + uploaded documents, narrowed to `document_ids` (a non-subset -> ApiError not_found,
    4.5). Stateless (session_id None): ready library documents, narrowed to `document_ids` (library only). Searchable
    and ready documents go to `document_ids`; the rest to `unsearchable_ids` / `not_ready_ids`. `held_laws` =
    documents.law_abbr, `cited_laws` = union of chunks.ref_laws (one SQL over the GIN column), both uppercase."""
    raise NotImplementedError("P4-A")


def law_check(anchors: QueryAnchors, scope: Scope) -> tuple[list[LawCheck], RefusalDecision | None]:
    """One LawCheck per distinct named law (anchors.laws + anchors.anchors[].law). Refuse (stage 2,
    `code:law_not_in_scope`, codes `law_not_in_scope:<ABBR>`) when any named law is neither held nor cited in
    scope. No law named -> ([], None)."""
    raise NotImplementedError("P4-A")
