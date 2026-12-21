"""P2-B section probe + locator check (I6) on synthetic trees; pdftotext is replaced by page texts."""

import importlib.util
from pathlib import Path

from footnote.ingest import chunk as ck
from footnote.ingest import model as m
from footnote.ingest import probe as pr
from footnote.settings import get_settings

_spec = importlib.util.spec_from_file_location("p2b_tree_fixtures", Path(__file__).with_name("test_tree.py"))
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)  # type: ignore[union-attr]


def _chunks():
    tree = T.parse(T.norm(T.STATUTE), m.Family.F1)
    return tree, ck.build_chunks(tree, get_settings(), "law")


def test_section_probe_finds_every_section_with_namespaces():
    tree, chunks = _chunks()
    p = pr.section_probe(tree, chunks)
    assert p.applies and (p.sections_total, p.sections_found, p.share) == (4, 4, 1.0)
    missing = [c for c in chunks if not (c.level == "leaf" and c.anchors.section == "2")]
    p2 = pr.section_probe(tree, missing)
    assert p2.share == 0.75 and p2.misses == ["main:2"]


def test_probe_does_not_apply_without_sections():
    tree = T.parse(T.norm(T.CONTRACT), m.Family.F9)
    assert not pr.section_probe(tree, ck.build_chunks(tree, get_settings(), "generic")).applies


def test_locator_is_whitespace_hyphen_and_superscript_insensitive(monkeypatch):
    tree, chunks = _chunks()
    pages = tree.doc.text.split(m.PAGE_SEP)
    # pdftotext breaks lines and hyphenates differently: the check must not care
    pages = [p.replace("Kündigung", "Kündi-\ngung").replace(" ", "  ") for p in pages]
    monkeypatch.setattr(pr, "pdf_pages_text", lambda path: pages)
    probe = pr.locator_check(Path("x.pdf"), chunks, pr.section_probe(tree, chunks))
    assert probe.locator_total == len([c for c in chunks if c.level == "leaf"])
    assert probe.locator_share == 1.0
    shifted = [pages[-1], *pages[:-1]]  # every page off by one
    monkeypatch.setattr(pr, "pdf_pages_text", lambda path: shifted)
    bad = pr.locator_check(Path("x.pdf"), chunks, probe)
    assert bad.locator_share < 0.5 and bad.locator_misses


def test_locator_fails_closed_when_pdftotext_fails(monkeypatch):
    tree, chunks = _chunks()
    monkeypatch.setattr(pr, "pdf_pages_text", lambda path: None)
    probe = pr.locator_check(Path("x.pdf"), chunks, pr.section_probe(tree, chunks))
    assert probe.locator_share == 0.0 and probe.locator_ok == 0
