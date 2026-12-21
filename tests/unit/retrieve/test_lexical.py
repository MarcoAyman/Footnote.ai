"""BM25 in RAM (P4-A acceptance 3, unit part): stemming, deterministic ranks, IDF over the scope, drops."""

from __future__ import annotations

import gc
import math
import uuid

import pytest

from footnote.retrieve.lexical import Bm25Store, text_sha256, tokenize
from footnote.retrieve.model import Scope
from footnote.types import StageStatus

D1, D2, D3 = uuid.UUID(int=0xA1 << 120), uuid.UUID(int=0xB2 << 120), uuid.UUID(int=0xC3 << 120)
LEAVES_1 = [
    (1, "Die Kündigungsfrist für den Mieter beträgt drei Monate.", "§ 573c Abs. 1 BGB"),
    (2, "Der Vermieter kann die Miete erhöhen.", "§ 558 BGB"),
    (3, "Die Kündigung bedarf der Schriftform.", "§ 568 BGB"),
]
LEAVES_2 = [
    (1, "The notice period for the tenant is three months.", None),
    (2, "Kündigungsfrist Kündigungsfrist Kündigungsfrist", None),
]
LEAVES_3 = [(1, "Kündigungsfrist im Arbeitsrecht. " * 3, None)]


def scope(*ids: uuid.UUID) -> Scope:
    return Scope(library_only=True, document_ids=sorted(ids))


@pytest.fixture
def store() -> Bm25Store:
    s = Bm25Store()
    s.add_leaves(D1, list(LEAVES_1), language="de", law="BGB", stand="2025-01-01")
    s.add_leaves(D2, list(LEAVES_2), language="en")
    return s


def test_tokenize_stems_and_keeps_section_numbers():
    assert tokenize("Kündigungsfristen nach § 573c", "de") == ["kundigungsfrist", "nach", "573c"]
    assert tokenize("Kündigungsfrist", "de") == tokenize("Kündigungsfristen", "de")
    assert tokenize("notice periods", "en") == ["notic", "period"]


def test_german_stemming_finds_the_singular(store):
    res, stems = store.search("Kündigungsfristen", scope(D1), top_k=10)
    assert res.status == StageStatus.OK and res.searched == 3
    assert "kundigungsfrist" in stems
    assert [h.chunk_id for h in res.hits] == [f"{D1.hex[:8]}:00001"]
    assert res.hits[0].matched == ["kundigungsfrist"]


def test_ranks_are_deterministic_and_tied_by_chunk_id():
    s = Bm25Store()
    s.add_leaves(D1, [(5, "Miete Miete", None), (4, "Miete Miete", None), (6, "Pacht", None)], language="de")
    a, _ = s.search("Miete", scope(D1), top_k=10)
    b, _ = s.search("Miete", scope(D1), top_k=10)
    assert [h.chunk_id for h in a.hits] == [f"{D1.hex[:8]}:00004", f"{D1.hex[:8]}:00005"]
    assert a.hits[0].score == a.hits[1].score
    assert a.model_dump(exclude={"ms"}) == b.model_dump(exclude={"ms"})
    assert [h.rank for h in a.hits] == [1, 2]


def test_bm25_score_by_hand():
    s = Bm25Store()
    s.add_leaves(D1, [(1, "Miete Pacht", None), (2, "Pacht", None)], language="de")
    res, _ = s.search("Miete", scope(D1), top_k=5)
    n, df, avgdl, dl, tf, k1, b = 2, 1, 1.5, 2, 1, 1.2, 0.75
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    want = idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))
    assert res.hits[0].score == pytest.approx(want, rel=1e-12)


def test_idf_over_the_scope_only(store):
    before, _ = store.search("Kündigungsfrist Miete", scope(D1), top_k=10)
    store.add_leaves(D3, list(LEAVES_3), language="de")  # loaded, but outside the query scope
    after, _ = store.search("Kündigungsfrist Miete", scope(D1), top_k=10)
    assert before.model_dump(exclude={"ms"}) == after.model_dump(exclude={"ms"})
    wider, _ = store.search("Kündigungsfrist Miete", scope(D1, D3), top_k=10)
    s1 = {h.chunk_id: h.score for h in before.hits}
    s2 = {h.chunk_id: h.score for h in wider.hits}
    assert s1[f"{D1.hex[:8]}:00001"] != s2[f"{D1.hex[:8]}:00001"]  # df and avgdl changed with the scope


def test_query_stemmed_in_both_languages(store):
    res, stems = store.search("notice periods", scope(D1, D2), top_k=10)
    assert {"notic", "period"} <= set(stems)
    assert [h.chunk_id for h in res.hits] == [f"{D2.hex[:8]}:00001"]


def test_facts_and_drop(store):
    f = store.facts(f"{D1.hex[:8]}:00001")
    assert (
        f is not None and f.law == "BGB" and f.stand == "2025-01-01" and f.anchor_label == "§ 573c Abs. 1 BGB"
    )
    assert f.text_sha256 == text_sha256("Die  Kündigungsfrist für den Mieter beträgt drei Monate.\n")
    sid = uuid.uuid4()
    store.add_leaves(D3, [(1, "Geheimwortxyz steht hier.", None)], language="de", session_id=sid)
    assert store.search("Geheimwortxyz", scope(D3), top_k=5)[0].hits
    store.drop_session(sid)
    assert D3 not in store.loaded()
    assert store.facts(f"{D3.hex[:8]}:00001") is None
    assert "geheimwortxyz" not in store._vocab  # no stem of the dropped upload is left
    assert store.search("Geheimwortxyz", scope(D3), top_k=5)[0].hits == []
    store.drop_document(D2)
    assert store.loaded() == [D1]


def test_no_text_kept_after_indexing():
    s = Bm25Store()
    secret = "Der geheime Vertrag regelt die Kaution ausführlich."
    s.add_leaves(D1, [(1, secret, None)], language="de")
    gc.collect()
    seen: list[str] = []

    def walk(obj, depth=0):
        if depth > 6:
            return
        if isinstance(obj, str):
            seen.append(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                walk(k, depth + 1)
                walk(v, depth + 1)
        elif isinstance(obj, (list, tuple, set)):
            for v in obj:
                walk(v, depth + 1)
        elif hasattr(obj, "__dict__"):
            walk(vars(obj), depth + 1)

    walk(vars(s))
    assert not any("geheime Vertrag" in x or "Kaution ausführlich" in x for x in seen)


def test_empty_scope_and_unknown_terms(store):
    res, _ = store.search("Kündigungsfrist", scope(), top_k=5)
    assert res.status == StageStatus.OK and res.hits == [] and res.searched == 0
    res, _ = store.search("Quantenchromodynamik", scope(D1), top_k=5)
    assert res.hits == [] and res.searched == 3


def test_top_k_keeps_ties_at_the_cut():
    s = Bm25Store()
    s.add_leaves(D1, [(i, "Miete", None) for i in range(1, 8)], language="de")
    res, _ = s.search("Miete", scope(D1), top_k=3)
    assert [h.ordinal for h in res.hits] == [1, 2, 3]
