"""Metric definitions (eval/tools/metrics.py) on synthetic items with an injected page-text function."""

import json

from eval.tools import metrics as M

Q1 = "Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig"
Q2 = "Die Gesellschaft wird durch den Abschluss des Gesellschaftsvertrags errichtet"
PAGES = {
    ("A01_bgb.pdf", 178): "§ 573c Fristen\n(1) " + Q1 + ". Die Kündigungsfrist verlängert sich.",
    ("A01_bgb.pdf", 242): "§ 705 Rechtsnatur\n(1) " + Q2 + ".",
}


def page_fn(file, page, mode="raw"):
    return PAGES.get((file, page), "")


def _item(iid, typ, answerable, gold=None, alt=None):
    return {
        "id": iid,
        "type": typ,
        "language": "de",
        "answerable": answerable,
        "gold": gold or [],
        "alt_gold": alt or [],
    }


def _g(file, page):
    return {
        "file": file,
        "pages": [page],
        "anchor": "",
        "char_start": 0,
        "char_end": 1,
        "quote_sha256": "0" * 64,
    }


ITEMS = [
    _item("de1-A1-001", "A1", True, [_g("A01_bgb.pdf", 178)]),
    _item("de1-A2-001", "A2", True, [_g("A01_bgb.pdf", 242)]),
    _item("de1-U1-001", "U1", False),
    _item("de1-U2-001", "U2", False),
    _item("de1-A3-001", "A3", True, [_g("A01_bgb.pdf", 178)]),
]
QUOTES = {"de1-A1-001": {0: Q1}, "de1-A2-001": {0: Q2}, "de1-A3-001": {0: Q1}}
RESULTS = {
    "de1-A1-001": {
        "status": "answered",
        "retrieved": [
            {"rank": 1, "file": "A03_ao.pdf", "pages": [3], "text": "Steuerpflichtige und Fristen"},
            {"rank": 2, "file": "A01_bgb.pdf", "pages": [178], "text": PAGES[("A01_bgb.pdf", 178)]},
        ],
        "citations": [{"file": "A01_bgb.pdf", "page": 178, "quote": Q1}],
        "judge_score": 5,
    },
    "de1-A2-001": {
        "status": "answered",
        "retrieved": [
            {"rank": 1, "file": "A01_bgb.pdf", "pages": [242], "text": PAGES[("A01_bgb.pdf", 242)]}
        ],
        "citations": [
            {"file": "A01_bgb.pdf", "page": 242, "quote": Q2},
            {"file": "A01_bgb.pdf", "page": 242, "quote": "Die Gesellschaft haftet niemals für irgendetwas"},
        ],
        "judge_score": 3,
    },
    "de1-U1-001": {"status": "refused", "refusal_reason": "code", "retrieved": [], "citations": []},
    "de1-U2-001": {"status": "answered", "retrieved": [], "citations": []},
}


def _run():
    return M.compute(ITEMS, RESULTS, page_fn=page_fn, quotes=QUOTES)


def test_retrieval_metrics():
    _, rows = _run()
    r = {x["id"]: x for x in rows}
    assert r["de1-A1-001"]["mrr_at_10"] == 0.5
    assert r["de1-A1-001"]["page_mrr_at_10"] == 0.5
    assert r["de1-A2-001"]["mrr_at_10"] == 1.0
    assert r["de1-A1-001"]["recall_at_5"] == 1.0
    assert r["de1-A3-001"]["mrr_at_10"] == 0.0 and r["de1-A3-001"]["failed"]


def test_citations_and_refusals():
    doc, rows = _run()
    r = {x["id"]: x for x in rows}
    assert r["de1-A1-001"]["correctly_cited"]
    assert not r["de1-A2-001"]["correctly_cited"]  # one raw citation fails re-verification
    assert r["de1-A2-001"]["n_citations_failed"] == 1
    m = doc["metrics"]
    assert m["correctly_cited"]["value"] == round(1 / 3, 6) and m["correctly_cited"]["n"] == 3
    assert m["exact_citation"]["value"] == 0.5 and m["exact_citation"]["n"] == 2
    assert m["fabricated_quote_rate"]["value"] == round(1 / 3, 6)
    assert m["refusal_accuracy"]["value"] == 0.5
    assert m["refusal_accuracy_by_code_U1"]["value"] == 1.0
    assert m["refusal_accuracy_by_evidence_U2_U3"]["value"] == 0.0
    assert m["refusals_by_reason"]["code"] == 1
    assert m["false_refusal_rate"]["value"] == 0.0
    assert m["answer_correctness_answered"]["value"] == 0.5


def test_failed_share_marks_run_invalid():
    doc, _ = _run()
    assert doc["failed_share"] == 0.2 and doc["invalid"]


def test_alt_gold_counts_as_relevant():
    item = _item(
        "de1-A6-001", "A6", True, [_g("A01_bgb.pdf", 178)], [dict(_g("A01_bgb.pdf", 242), alt_for=0)]
    )
    res = {
        "de1-A6-001": {
            "status": "answered",
            "retrieved": [
                {"rank": 1, "file": "A01_bgb.pdf", "pages": [242], "text": PAGES[("A01_bgb.pdf", 242)]}
            ],
            "citations": [],
        }
    }
    _, rows = M.compute([item], res, page_fn=page_fn, quotes={"de1-A6-001": {0: Q1, 1: Q2}})
    assert rows[0]["mrr_at_10"] == 1.0
    assert rows[0]["ndcg_at_10"] == 1.0


def test_canonical_json_is_byte_stable():
    doc, _ = _run()
    a = M.canonical(doc)
    assert a == M.canonical(json.loads(a))
    assert M.canonical({"b": 1.23456789, "a": [0.1]}) == '{"a":[0.1],"b":1.234568}'
