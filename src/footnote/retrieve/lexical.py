"""Q3 BM25 arm, in RAM (plan 9.2; P4-A).

PyStemmer Snowball (`retrieval.stemmer_languages`) with a memoised word -> stem map; a document's leaves are stemmed
with its own language (documents.language), the query with both. Per-document numpy CSR postings; per query the
scope's postings are merged and IDF/avgdl computed over the scope (k1, b from settings). The library is built in a
threadpool at API start (never blocking the event loop; build ms in /health); session uploads are added when the
session is first used and dropped on session delete / idle. Decrypted text is discarded after tokenising.

Memory hygiene: only library text goes through the memoising stemmers. Session uploads and queries use stemmers with
the cache off, and the shared vocabulary is reference-counted, so a dropped upload leaves no stem behind that no
other loaded document holds.

Scoring: Okapi BM25 with the non-negative IDF `ln(1 + (N - df + 0.5) / (df + 0.5))`, N, df and avgdl over the scope's
leaves only. Query stems are the sorted union of the German and English stems, each counted once. Sums run in a fixed
order (scope documents by id, stems sorted), so equal inputs give equal floats.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any

import numpy as np
import Stemmer

from footnote.db.repos import chunks as chunks_repo
from footnote.retrieve.model import ArmHit, ArmName, ArmResult, ChunkFacts, QueryCode, Scope
from footnote.settings import Settings
from footnote.types import StageStatus, chunk_display_id

_TOKEN = re.compile(r"\w+")
_LANG = {"de": "german", "en": "english"}
_LIB_CACHE = 100_000  # memoised words per library stemmer


def _norm_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def text_sha256(text: str) -> str:
    """sha256 of the normalised leaf text (NFC, whitespace runs -> one space): the fuse merge key."""
    return hashlib.sha256(_norm_text(text).encode("utf-8")).hexdigest()


class _Stemmers:
    """Thread-safe PyStemmer access: cached stemmers for library text, uncached ones for uploads and queries."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._made: dict[tuple[str, bool], Stemmer.Stemmer] = {}

    def stem(self, words: list[str], algorithm: str, *, cached: bool) -> list[str]:
        with self._lock:
            st = self._made.get((algorithm, cached))
            if st is None:
                st = Stemmer.Stemmer(algorithm, _LIB_CACHE if cached else 0)
                self._made[(algorithm, cached)] = st
            return st.stemWords(words)


_STEMMERS = _Stemmers()


def _algorithm(language: str) -> str:
    return _LANG.get(language, language if language in _LANG.values() else "german")


def _tokens(text: str, language: str, *, cached: bool) -> list[str]:
    words = [w.lower() for w in _TOKEN.findall(unicodedata.normalize("NFC", text))]
    plain = [i for i, w in enumerate(words) if not any(ch.isdigit() for ch in w)]
    if plain:
        stems = _STEMMERS.stem([words[i] for i in plain], _algorithm(language), cached=cached)
        for i, st in zip(plain, stems, strict=True):
            words[i] = st
    return words


def tokenize(text: str, language: str) -> list[str]:
    """Lowercase word tokens (letters/digits, §-numbers like 573c kept), stemmed for `language` (de|en)."""
    return _tokens(text, language, cached=False)


@dataclass
class _Doc:
    document_id: uuid.UUID
    session_id: uuid.UUID | None
    fingerprint: str | None
    chunk_ids: list[str]
    ordinals: np.ndarray  # int64, ordinal order
    lengths: np.ndarray  # float64 tokens per leaf
    terms: np.ndarray  # int64 sorted unique term ids
    indptr: np.ndarray  # int64, len(terms) + 1
    leaf: np.ndarray  # int64 leaf index per posting
    tf: np.ndarray  # float64 term frequency per posting


@dataclass(frozen=True)
class _Leaf:
    display_id: str
    ordinal: int
    text: str
    anchor_label: str | None


@dataclass(frozen=True)
class _DocMeta:
    document_id: uuid.UUID
    session_id: uuid.UUID | None
    language: str
    law: str | None
    stand: str | None
    fingerprint: str | None


_DOC_SQL = (
    "SELECT d.id, d.session_id, d.language, d.law_abbr, d.stand, d.fingerprint FROM documents d "
    "WHERE d.status = 'ready' AND d.searchable "
)


class Bm25Store:
    """Process singleton holding postings + ChunkFacts for every loaded document."""

    build_ms: int | None

    def __init__(self) -> None:
        self.build_ms = None
        self._lock = threading.RLock()
        self._docs: dict[uuid.UUID, _Doc] = {}
        self._facts: dict[str, ChunkFacts] = {}
        self._vocab: dict[str, int] = {}
        self._stem_of: dict[int, str] = {}
        self._refs: dict[int, int] = {}  # term id -> loaded documents holding it
        self._next_id = 0
        self._k1 = 1.2  # = retrieval.bm25_k1 (frozen); set from settings on every build / ensure
        self._b = 0.75  # = retrieval.bm25_b

    # --- loading -----------------------------------------------------------------------------------

    def _configure(self, settings: Settings) -> None:
        self._k1 = settings.retrieval.bm25_k1
        self._b = settings.retrieval.bm25_b

    def _metas(self, conn: Any, where: str, params: Any) -> list[_DocMeta]:
        rows = conn.execute(_DOC_SQL + where + " ORDER BY d.id", params).fetchall()
        return [_DocMeta(*r) for r in rows]

    def _load(self, conn: Any, meta: _DocMeta, *, keys: Any) -> None:
        """Decrypt one document's leaves, index them, drop the text."""
        rows = chunks_repo.list_for_document(conn, meta.document_id, keys=keys, level="leaf")
        self._index(meta, rows)

    def add_leaves(
        self,
        document_id: uuid.UUID,
        leaves: list[tuple[int, str, str | None]],
        *,
        language: str = "de",
        law: str | None = None,
        stand: str | None = None,
        session_id: uuid.UUID | None = None,
        fingerprint: str | None = None,
    ) -> None:
        """Index (ordinal, text, anchor_label) leaves of one document without the database (tests, eval tools)."""
        meta = _DocMeta(document_id, session_id, language, law, stand, fingerprint)
        rows = [_Leaf(chunk_display_id(document_id, o), o, t, a) for o, t, a in sorted(leaves)]
        self._index(meta, rows)

    def _index(self, meta: _DocMeta, rows: list[Any]) -> None:
        """Tokenise leaves (objects with display_id, ordinal, text, anchor_label) and swap the postings in."""
        cached = meta.session_id is None
        per_leaf: list[dict[str, int]] = []
        facts: list[ChunkFacts] = []
        lengths: list[int] = []
        for r in rows:
            toks = _tokens(r.text, meta.language, cached=cached)
            counts: dict[str, int] = {}
            for t in toks:
                counts[t] = counts.get(t, 0) + 1
            per_leaf.append(counts)
            lengths.append(len(toks))
            facts.append(
                ChunkFacts(
                    chunk_id=r.display_id,
                    document_id=meta.document_id,
                    ordinal=r.ordinal,
                    law=meta.law,
                    stand=meta.stand,
                    text_sha256=text_sha256(r.text),
                    anchor_label=r.anchor_label,
                )
            )
        ordinals = [r.ordinal for r in rows]
        rows.clear()  # the decrypted text goes here (the caller's list too)
        stems = sorted({t for c in per_leaf for t in c})
        with self._lock:
            self._drop(meta.document_id)
            ids = []
            for st in stems:
                tid = self._vocab.get(st)
                if tid is None:
                    tid = self._next_id
                    self._next_id += 1
                    self._vocab[st] = tid
                    self._stem_of[tid] = st
                self._refs[tid] = self._refs.get(tid, 0) + 1
                ids.append(tid)
            col = dict(zip(stems, ids, strict=True))
            order = np.argsort(np.asarray(ids, dtype=np.int64), kind="stable")
            terms = np.asarray(ids, dtype=np.int64)[order]
            buckets: list[list[tuple[int, int]]] = [[] for _ in stems]
            pos_of = {int(ids[j]): k for k, j in enumerate(order)}
            for li, counts in enumerate(per_leaf):
                for st, n in counts.items():
                    buckets[pos_of[col[st]]].append((li, n))
            indptr = np.zeros(len(stems) + 1, dtype=np.int64)
            indptr[1:] = np.cumsum([len(b) for b in buckets])
            flat = [p for b in buckets for p in b]
            self._docs[meta.document_id] = _Doc(
                document_id=meta.document_id,
                session_id=meta.session_id,
                fingerprint=meta.fingerprint,
                chunk_ids=[f.chunk_id for f in facts],
                ordinals=np.asarray(ordinals, dtype=np.int64),
                lengths=np.asarray(lengths, dtype=np.float64),
                terms=terms,
                indptr=indptr,
                leaf=np.asarray([p[0] for p in flat], dtype=np.int64),
                tf=np.asarray([p[1] for p in flat], dtype=np.float64),
            )
            for f in facts:
                self._facts[f.chunk_id] = f

    def _drop(self, document_id: uuid.UUID) -> None:
        with self._lock:
            doc = self._docs.pop(document_id, None)
            if doc is None:
                return
            for cid in doc.chunk_ids:
                self._facts.pop(cid, None)
            for tid in doc.terms.tolist():
                left = self._refs.get(tid, 0) - 1
                if left > 0:
                    self._refs[tid] = left
                    continue
                self._refs.pop(tid, None)
                st = self._stem_of.pop(tid, None)
                if st is not None:
                    self._vocab.pop(st, None)

    def build_library(self, conn: Any, *, keys: Any, settings: Settings) -> None:
        """(Re)load every ready, searchable library document; library documents no longer there are dropped."""
        t0 = time.perf_counter()
        self._configure(settings)
        metas = self._metas(conn, "AND d.scope = 'library'", ())
        keep = {m.document_id for m in metas}
        with self._lock:
            gone = [d for d, doc in self._docs.items() if doc.session_id is None and d not in keep]
        for did in gone:
            self._drop(did)
        for meta in metas:
            self._load(conn, meta, keys=keys)
        self.build_ms = int((time.perf_counter() - t0) * 1000)

    def ensure_documents(
        self, conn: Any, document_ids: list[uuid.UUID], *, keys: Any, settings: Settings | None = None
    ) -> int:
        """Load the given ready, searchable documents not loaded yet or re-ingested since (fingerprint changed).
        Returns how many were (re)loaded."""
        if settings is not None:
            self._configure(settings)
        if not document_ids:
            return 0
        metas = self._metas(conn, "AND d.id = ANY(%s::uuid[])", (list(document_ids),))
        n = 0
        for meta in metas:
            with self._lock:
                have = self._docs.get(meta.document_id)
            if have is None or have.fingerprint != meta.fingerprint:
                self._load(conn, meta, keys=keys)
                n += 1
        return n

    def ensure_scope(self, conn: Any, scope: Scope, *, keys: Any, settings: Settings | None = None) -> int:
        """Make every searchable document of `scope` searchable here (call before `search`)."""
        return self.ensure_documents(conn, list(scope.document_ids), keys=keys, settings=settings)

    def ensure_session(self, conn: Any, session_id: uuid.UUID, *, keys: Any, settings: Settings) -> None:
        """Load the session's ready uploads not loaded yet (idempotent); attached library documents too."""
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM documents WHERE session_id = %(sid)s UNION "
                "SELECT document_id FROM session_documents WHERE session_id = %(sid)s",
                {"sid": session_id},
            ).fetchall()
        ]
        self.ensure_documents(conn, sorted(ids), keys=keys, settings=settings)

    def drop_session(self, session_id: uuid.UUID) -> None:
        with self._lock:
            mine = [d for d, doc in self._docs.items() if doc.session_id == session_id]
            for did in mine:
                self._drop(did)

    def drop_document(self, document_id: uuid.UUID) -> None:
        self._drop(document_id)

    def loaded(self) -> list[uuid.UUID]:
        """Loaded document ids, sorted (tests, /health)."""
        with self._lock:
            return sorted(self._docs)

    def facts(self, chunk_id: str) -> ChunkFacts | None:
        with self._lock:
            return self._facts.get(chunk_id)

    # --- search ------------------------------------------------------------------------------------

    def query_stems(self, query: str) -> list[str]:
        """Sorted unique stems of the query under both stemmers."""
        out: set[str] = set()
        for lang in ("de", "en"):
            out.update(_tokens(query, lang, cached=False))
        return sorted(out)

    def search(self, query: str, scope: Scope, *, top_k: int) -> tuple[ArmResult, list[str]]:
        """-> (arm result ranked by (score desc, chunk_id asc), the query stems used)."""
        t0 = time.perf_counter()
        stems = self.query_stems(query)
        try:
            with self._lock:
                hits, searched = self._search(stems, scope, top_k)
        except Exception:  # noqa: BLE001 - an arm failure is listed, never raised (Q5)
            return (
                ArmResult(
                    arm=ArmName.BM25,
                    status=StageStatus.FAILED,
                    ms=int((time.perf_counter() - t0) * 1000),
                    code=QueryCode.ARM_FAILED.value,
                ),
                stems,
            )
        return (
            ArmResult(
                arm=ArmName.BM25,
                status=StageStatus.OK,
                ms=int((time.perf_counter() - t0) * 1000),
                searched=searched,
                hits=hits,
            ),
            stems,
        )

    def _search(self, stems: list[str], scope: Scope, top_k: int) -> tuple[list[ArmHit], int]:
        docs = [self._docs[d] for d in sorted(scope.document_ids) if d in self._docs]
        n_leaves = sum(len(d.chunk_ids) for d in docs)
        if n_leaves == 0:
            return [], 0
        avgdl = float(sum(float(d.lengths.sum()) for d in docs)) / n_leaves
        k1, b = self._k1, self._b
        terms = [(st, self._vocab[st]) for st in stems if st in self._vocab]
        # postings per (term, doc) in scope -> df over the scope
        slices: list[tuple[str, list[tuple[_Doc, slice]]]] = []
        for st, tid in terms:
            per: list[tuple[_Doc, slice]] = []
            for d in docs:
                i = int(np.searchsorted(d.terms, tid))
                if i < len(d.terms) and int(d.terms[i]) == tid:
                    per.append((d, slice(int(d.indptr[i]), int(d.indptr[i + 1]))))
            if per:
                slices.append((st, per))
        scores: dict[uuid.UUID, np.ndarray] = {}
        for _st, per in slices:
            df = sum(s.stop - s.start for _, s in per)
            idf = math.log(1.0 + (n_leaves - df + 0.5) / (df + 0.5))
            for d, s in per:
                leaf = d.leaf[s]
                tf = d.tf[s]
                norm = k1 * (1.0 - b + b * d.lengths[leaf] / avgdl)
                arr = scores.get(d.document_id)
                if arr is None:
                    arr = np.zeros(len(d.chunk_ids), dtype=np.float64)
                    scores[d.document_id] = arr
                arr[leaf] += idf * tf * (k1 + 1.0) / (tf + norm)
        cands: list[tuple[float, str, _Doc, int]] = []
        for d in docs:
            arr = scores.get(d.document_id)
            if arr is None:
                continue
            idx = np.flatnonzero(arr > 0)
            if len(idx) > top_k:  # keep everything tied with the k-th best of this document
                kth = np.partition(arr[idx], len(idx) - top_k)[len(idx) - top_k]
                idx = idx[arr[idx] >= kth]
            cands.extend((float(arr[i]), d.chunk_ids[int(i)], d, int(i)) for i in idx)
        cands.sort(key=lambda c: (-c[0], c[1]))
        hits: list[ArmHit] = []
        for rank, (score, cid, d, li) in enumerate(cands[:top_k], start=1):
            matched = [st for st, per in slices for dd, s in per if dd is d and np.any(d.leaf[s] == li)]
            hits.append(
                ArmHit(
                    chunk_id=cid,
                    document_id=d.document_id,
                    ordinal=int(d.ordinals[li]),
                    rank=rank,
                    score=score,
                    matched=matched,
                )
            )
        return hits, n_leaves


_STORE: Bm25Store | None = None
_STORE_LOCK = threading.Lock()


def get_store() -> Bm25Store:
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = Bm25Store()
        return _STORE


def reset_store() -> None:
    """Forget the singleton (tests)."""
    global _STORE
    with _STORE_LOCK:
        _STORE = None
