"""Independent BM25 baseline (eval/tools/baseline_bm25.py)."""

from eval.tools import baseline_bm25 as BM


def test_ranks_the_matching_page_first_and_is_deterministic():
    idx = BM.build(
        {
            ("a.pdf", 1): "Die Kündigungsfrist für den Vermieter verlängert sich nach fünf Jahren.",
            ("a.pdf", 2): "Der Mieter zahlt die Miete monatlich im Voraus.",
            ("b.pdf", 1): "Umsatzsteuer auf Beherbergungsumsätze von Hotels.",
        }
    )
    hits = idx.search("Kündigungsfrist Vermieter", k=3)
    assert hits[0][:2] == ("a.pdf", 1)
    assert idx.search("Kündigungsfrist Vermieter", k=3) == hits
    assert idx.search("Raumfahrt", k=3) == []


def test_ties_break_by_file_then_page():
    idx = BM.build({("b.pdf", 1): "gleich text", ("a.pdf", 2): "gleich text", ("a.pdf", 1): "gleich text"})
    assert [h[:2] for h in idx.search("gleich", k=3)] == [("a.pdf", 1), ("a.pdf", 2), ("b.pdf", 1)]
