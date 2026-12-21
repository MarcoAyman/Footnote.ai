"""Normaliser, verbatim matching, offsets and page text (eval/tools/text.py)."""

import shutil

import pytest

from eval.tools import text as T


def test_normalise_unifies_and_collapses():
    raw = "Kündigungs-\nfrist  „Stundenhotel“ ‑‑FA‑‑\u00adx ﬁnal 2Entscheidend"
    assert T.normalise(raw) == 'Kündigungsfrist "Stundenhotel" --FA--x final Entscheidend'


def test_hyphen_kept_before_capital():
    assert T.normalise("Arbeits-\nVertrag") == "Arbeits- Vertrag"


def test_verbatim_ignores_whitespace_punctuation_and_hyphenation():
    page = "Die Kündigung ist spätestens am dritten Werk-\ntag eines Kalendermonats zulässig."
    assert T.verbatim("die Kündigung ist spätestens am dritten Werktag", page)
    assert not T.verbatim("die Kündigung ist spätestens am vierten Werktag", page)
    assert not T.verbatim("   ", page)


def test_locate_returns_canonical_slice():
    norm = T.normalise("(1) Die Kündigung ist spätestens am dritten Werktag zulässig.")
    span = T.locate("Kündigung ist spätestens", norm)
    assert span is not None
    assert norm[span[0] : span[1]] == "Kündigung ist spätestens"
    assert T.locate("nicht vorhanden hier", norm) is None


def test_content_tokens_drop_stopwords_and_stem():
    toks = T.content_tokens("Die Kündigungsfristen der Vermieter und § 573c")
    assert "die" not in toks and "und" not in toks
    assert "573c" in toks
    assert T.stem("kündigungen") == "kündig"
    assert T.stem("2024") == "2024"


def test_sha256_text():
    assert T.sha256_text("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="poppler-utils not installed")
def test_split_pages_equal_single_page_calls():
    import subprocess

    path = T.doc_path("A01_bgb.pdf")
    whole = T.pages("A01_bgb.pdf")
    for p in (1, 178):
        one = subprocess.run(
            ["pdftotext", "-q", "-enc", "UTF-8", "-f", str(p), "-l", str(p), str(path), "-"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert one.rstrip("\f") == whole[p - 1]
    assert "§ 573c" in T.norm_page("A01_bgb.pdf", 178)
