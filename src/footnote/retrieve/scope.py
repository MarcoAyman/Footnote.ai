"""Q2 scope + the code-level law check (P4-A).

The scope is the set of documents one query may search (4.5): a session's attached library documents and its uploads,
or the ready library for a stateless ask, narrowed to `document_ids`. Laws are compared uppercase: `held_laws` from
documents.law_abbr, `cited_laws` from chunks.ref_laws (ingest refs.py stores them uppercase). A law named in the query
that is neither held nor cited by any document in scope is refused by code before any search (Q3 decision).
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from typing import Any

from footnote.api.errors import ApiError
from footnote.db.repos import chunks as chunks_repo
from footnote.retrieve.model import LawCheck, LawStatus, QueryAnchors, QueryCode, RefusalDecision, Scope
from footnote.types import ErrorCode, RefusalReason

_VISIBLE_SESSION = "EXISTS (SELECT 1 FROM sessions s WHERE s.id = %(sid)s AND s.status <> 'deleting')"
_COUNTS_MAX = 64
# Per-law document counts of recent scopes, keyed by the scope's ids (Scope itself only lists the laws).
_COUNTS: OrderedDict[tuple[uuid.UUID, ...], tuple[dict[str, int], dict[str, int]]] = OrderedDict()
_COUNTS_LOCK = threading.Lock()


def _remember(ids: tuple[uuid.UUID, ...], held: dict[str, int], cited: dict[str, int]) -> None:
    with _COUNTS_LOCK:
        _COUNTS[ids] = (held, cited)
        _COUNTS.move_to_end(ids)
        while len(_COUNTS) > _COUNTS_MAX:
            _COUNTS.popitem(last=False)


def _recall(ids: tuple[uuid.UUID, ...]) -> tuple[dict[str, int], dict[str, int]] | None:
    with _COUNTS_LOCK:
        return _COUNTS.get(ids)


def _candidates(conn: Any, session_id: uuid.UUID | None, explicit: bool) -> list[tuple[Any, ...]]:
    cols = "SELECT d.id, d.status, d.searchable, d.law_abbr FROM documents d "
    if session_id is None:
        where = "WHERE d.scope = 'library'" + ("" if explicit else " AND d.status = 'ready'")
        return conn.execute(cols + where + " ORDER BY d.id").fetchall()
    return conn.execute(
        cols + "WHERE (d.session_id = %(sid)s OR d.id IN "
        "(SELECT document_id FROM session_documents WHERE session_id = %(sid)s)) "
        f"AND {_VISIBLE_SESSION} ORDER BY d.id",
        {"sid": session_id},
    ).fetchall()


def resolve_scope(
    conn: Any, *, session_id: uuid.UUID | None, document_ids: Sequence[uuid.UUID] | None, keys: Any
) -> Scope:
    """Session: its attached + uploaded documents, narrowed to `document_ids` (a non-subset -> ApiError not_found,
    4.5). Stateless (session_id None): ready library documents, narrowed to `document_ids` (library only). Searchable
    and ready documents go to `document_ids`; the rest to `unsearchable_ids` / `not_ready_ids`. `held_laws` =
    documents.law_abbr, `cited_laws` = union of chunks.ref_laws (one SQL over the GIN column), both uppercase."""
    if (
        session_id is not None
        and conn.execute(
            "SELECT 1 FROM sessions WHERE id = %s AND status <> 'deleting'", (session_id,)
        ).fetchone()
        is None
    ):
        raise ApiError(ErrorCode.NOT_FOUND)
    rows = _candidates(conn, session_id, document_ids is not None)
    if document_ids is not None:
        want = set(document_ids)
        if not want <= {r[0] for r in rows}:
            raise ApiError(ErrorCode.NOT_FOUND)
        rows = [r for r in rows if r[0] in want]
    ready = [r for r in rows if r[1] == "ready" and r[2]]
    ids = sorted(r[0] for r in ready)
    held: dict[str, int] = {}
    for r in ready:
        if r[3]:
            held[r[3].upper()] = held.get(r[3].upper(), 0) + 1
    cited = chunks_repo.cited_law_counts(conn, ids) if ids else {}
    _remember(tuple(ids), held, cited)
    return Scope(
        library_only=session_id is None,
        document_ids=ids,
        unsearchable_ids=sorted(r[0] for r in rows if r[1] == "ready" and not r[2]),
        not_ready_ids=sorted(r[0] for r in rows if r[1] != "ready"),
        held_laws=sorted(held),
        cited_laws=sorted(cited),
    )


def named_laws(anchors: QueryAnchors) -> list[str]:
    """Distinct laws named in the query (mentions + anchor laws), uppercase, sorted."""
    names = {m.abbr.upper() for m in anchors.laws} | {a.law.upper() for a in anchors.anchors if a.law}
    return sorted(names)


def law_check(
    anchors: QueryAnchors,
    scope: Scope,
    *,
    counts: tuple[Mapping[str, int], Mapping[str, int]] | None = None,
) -> tuple[list[LawCheck], RefusalDecision | None]:
    """One LawCheck per distinct named law (anchors.laws + anchors.anchors[].law). Refuse (stage 2,
    `code:law_not_in_scope`, codes `law_not_in_scope:<ABBR>`) when any named law is neither held nor cited in
    scope. No law named -> ([], None).

    `counts` = (held, cited) uppercase law -> documents in scope; by default the counts `resolve_scope` saw for
    this scope (else 1 / 0 from the scope's lists)."""
    names = named_laws(anchors)
    if not names:
        return [], None
    held_n, cited_n = counts or _recall(tuple(scope.document_ids)) or ({}, {})
    held_set, cited_set = set(scope.held_laws), set(scope.cited_laws)
    checks: list[LawCheck] = []
    missing: list[str] = []
    for abbr in names:
        h = int(held_n.get(abbr, 1)) if abbr in held_set else 0
        c = int(cited_n.get(abbr, 1)) if abbr in cited_set else 0
        status = LawStatus.HELD if h else LawStatus.CITED if c else LawStatus.MISSING
        if status is LawStatus.MISSING:
            missing.append(abbr)
        checks.append(LawCheck(abbr=abbr, status=status, held_by=h, cited_by=c))
    if not missing:
        return checks, None
    return checks, RefusalDecision(
        refuse=True,
        reason=RefusalReason.CODE_LAW_NOT_IN_SCOPE,
        stage=2,
        codes=[f"{QueryCode.LAW_NOT_IN_SCOPE.value}:{abbr}" for abbr in missing],
    )
