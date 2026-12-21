"""P2-B ref_laws (P9): laws cited, uppercase, sorted, unique, never the held law."""

from footnote.ingest.refs import cited_laws


def test_cited_laws_patterns_and_held_law_excluded():
    text = (
        "Nach § 573c Abs. 1 BGB und §§ 1, 2 UStG sowie Art. 3 GG und Art. 6 Abs. 1 Buchst. f DSGVO gilt dies."
    )
    assert cited_laws(text, None) == ["BGB", "DSGVO", "GG", "USTG"]
    assert cited_laws(text, "BGB") == ["DSGVO", "GG", "USTG"]


def test_bare_references_and_gazettes_are_not_laws():
    assert cited_laws("vgl. § 578 Abs. 3 Satz 1", "BGB") == []
    assert cited_laws("BGBl. I S. 42 und ABl. EU L 39", None) == []
