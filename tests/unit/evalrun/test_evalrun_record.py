"""footnote.evalrun.record: StageRecords -> the metrics.py input row (synthetic data only)."""

from footnote.evalrun import record

DOC = "11111111-2222-3333-4444-555555555555"


def _fuse(n=3, refusal=None, anchor_hit=False, signal=0.6):
    return {
        "name": "fuse",
        "detail": {
            "fused": [
                {"chunk_id": f"11111111:{i:05d}", "document_id": DOC, "ordinal": i, "rank": i}
                for i in range(1, n + 1)
            ],
            "grade": {"grade": "ok", "signal": signal, "anchor_hit": anchor_hit},
            "refusal": refusal,
        },
    }


def _lookup(doc, ordinal):
    return None if ordinal == 2 else ("a.pdf", ordinal, ordinal + 1, f"leaf {ordinal}")


def test_retrieved_keeps_ranks_when_a_leaf_is_missing():
    rows = record.retrieved([_fuse(3)], 10, _lookup)
    assert [r["rank"] for r in rows] == [1, 2, 3]
    assert rows[0] == {
        "rank": 1,
        "chunk_id": "11111111:00001",
        "file": "a.pdf",
        "pages": [1, 2],
        "text": "leaf 1",
    }
    assert rows[1]["file"] is None and rows[1]["text"] == ""


def test_retrieved_cut_at_top_k():
    assert len(record.retrieved([_fuse(12)], 10, lambda d, o: ("a.pdf", 1, 1, "x"))) == 10


def test_raw_citations_before_any_cut():
    stages = [
        {"name": "select", "detail": {"passages": [{"label": "S1", "file": "a.pdf", "page_start": 4}]}},
        {
            "name": "generate",
            "detail": {
                "reply": {
                    "citations": [
                        {"n": 1, "source": "S1", "quote": "verbatim"},
                        {"n": 2, "source": "S1", "quote": "invented"},
                        {"n": 3, "source": "S9", "quote": "no such block"},
                    ]
                }
            },
        },
        {"name": "verify", "detail": {"checks": [{"n": 1, "page": 5}, {"n": 2, "page": None}]}},
    ]
    assert record.raw_citations(stages) == [
        {"file": "a.pdf", "page": 5, "quote": "verbatim"},
        {"file": "a.pdf", "page": 4, "quote": "invented"},
        {"file": None, "page": None, "quote": "no such block"},
    ]


def test_reason_buckets():
    assert record.map_reason("code:law_not_in_scope") == "code"
    assert record.map_reason("code:no_evidence") == "grade"
    assert record.map_reason("verify:none_backed") == "verify"
    assert record.map_reason("model") == "model"
    assert record.map_reason(None) is None


def test_full_row_contract():
    row = record.result_row(
        "x1",
        status="refused",
        refusal_reason="code:no_evidence",
        stages=[_fuse(1)],
        top_k=10,
        lookup=_lookup,
        retrieval_only=False,
    )
    assert set(row) == {"item_id", "status", "refusal_reason", "retrieved", "citations", "judge_score"}
    assert row["refusal_reason"] == "grade" and row["judge_score"] is None


def test_retrieval_only_status_from_retrieval_stage():
    kw = {"stages": [_fuse(1)], "top_k": 10, "lookup": _lookup, "retrieval_only": True}
    ans = record.result_row("a", status="answered", refusal_reason=None, **kw)
    assert (ans["status"], ans["refusal_reason"], ans["citations"]) == ("answered", None, [])
    kw["stages"] = [_fuse(1, refusal={"reason": "code:no_evidence"})]
    graded = record.result_row("b", status="answered", refusal_reason=None, **kw)
    assert (graded["status"], graded["refusal_reason"]) == ("refused", "grade")
    code = record.result_row(
        "c", status="refused", refusal_reason="code:law_not_in_scope", **{**kw, "stages": []}
    )
    assert (code["status"], code["refusal_reason"], code["retrieved"]) == ("refused", "code", [])
    failed = record.result_row("d", status="failed", refusal_reason=None, **kw)
    assert failed["status"] == "failed"


def test_grade_info():
    assert record.grade_info([_fuse(1, anchor_hit=True, signal=0.4)]) == {
        "grade": "ok",
        "signal": 0.4,
        "anchor_hit": True,
    }
    assert record.grade_info([]) is None
