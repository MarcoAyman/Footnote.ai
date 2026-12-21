"""Item schema, public form and excerpt cap (eval/tools/items.py)."""

from eval.tools import items as I


def _private(file="A01_bgb.pdf", quote="Die Kündigung ist spätestens am dritten Werktag zulässig"):
    return {
        "id": "de1-A1-001",
        "question": "Bis wann muss nach § 573c BGB gekündigt werden?",
        "language": "de",
        "type": "A1",
        "answerable": True,
        "group": "g001",
        "gold": [
            {
                "file": file,
                "pages": [178],
                "anchor": "§ 573c BGB",
                "char_start": 10,
                "char_end": 60,
                "quote_sha256": "a" * 64,
                "quote": quote,
                "mode": "raw",
            }
        ],
        "alt_gold": [],
        "reference_answer": "Am dritten Werktag.",
        "family": "A",
        "drafted_by": "ollama:test",
        "checked_by": ["code", "builder"],
    }


def test_private_item_valid():
    assert I.validate(_private(), public=False) == []


def test_public_form_strips_quote_and_keeps_excerpt():
    pub = I.to_public(_private())
    assert "quote" not in pub["gold"][0]
    assert pub["gold"][0]["excerpt"].startswith("Die Kündigung")
    assert pub["reference_answer"] == "Am dritten Werktag."
    assert I.validate(pub) == []


def test_fetch_only_item_drops_reference_answer():
    it = _private(file="C19_gdw-mietvertrag-allgemein-2021.pdf")
    it["gold"][0]["pages"] = [3]
    pub = I.to_public(it)
    assert "reference_answer" not in pub
    assert I.validate(pub) == []


def test_excerpt_cap():
    long = "wort " * 100
    ex = I.excerpt(long.strip())
    assert len(ex) <= I.EXCERPT_MAX and ex.endswith("…")
    assert I.excerpt("kurz") == "kurz"


def test_schema_errors():
    it = _private()
    it["type"] = "U1"
    assert "answerable does not match type" in I.validate(it, public=False)
    it = _private()
    it["gold"][0]["file"] = "B29_erstellungsbericht-gmbh-2024.pdf"
    assert any("excluded" in e for e in I.validate(it, public=False))
    pub = I.to_public(_private())
    pub["gold"][0]["quote"] = "x"
    assert any("quote in public form" in e for e in I.validate(pub))


def test_content_share():
    assert I.content_share("Kündigung Vermieter Frist", "Die Kündigung durch den Vermieter") == 2 / 3
