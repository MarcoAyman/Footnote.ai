"""P2-B metadata (I6): DocMeta from page 1 / decision head, ref_laws on chunks, probe warnings, counts-only record."""

import importlib.util
from pathlib import Path

from footnote.ingest import chunk as ck
from footnote.ingest import metadata as md
from footnote.ingest import model as m
from footnote.ingest import probe as pr
from footnote.runs.stage import StageTimer
from footnote.settings import get_settings

_spec = importlib.util.spec_from_file_location("p2b_tree_fixtures", Path(__file__).with_name("test_tree.py"))
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)  # type: ignore[union-attr]
S = get_settings()


def _run(pages, family, monkeypatch):
    tree = T.parse(T.norm(pages), family)
    mode = "law" if ck.chunker_for(tree) is m.Chunker.LAW else "generic"
    chunks = m.ChunkResult(
        chunker=ck.chunker_for(tree),
        chunks=ck.build_chunks(tree, S, mode),
        coverage=m.CoverageAudit(body_chars=0, covered_chars=0, gap_share=0.0),
    )
    monkeypatch.setattr(pr, "pdf_pages_text", lambda path: tree.doc.text.split(m.PAGE_SEP))
    ctx = m.DocContext(
        source=m.DocSource(
            document_id="x", scope="library", name="x.pdf", sha256="0", bytes=1, family=family
        ),
        pdf=b"",
        pdf_path=Path("x.pdf"),
        workdir=Path("."),
        settings=S,
        job="t",
    )
    rec = StageTimer(6, "metadata")
    return md.extract_metadata(ctx, rec, tree, chunks), rec


def test_statute_meta_refs_and_probe(monkeypatch):
    out, rec = _run(T.STATUTE, m.Family.F1, monkeypatch)
    meta = out.meta
    assert (meta.law_abbr, meta.title, meta.doc_kind, meta.pages) == (
        "MietG",
        "Mietgesetz (MietG)",
        "statute",
        3,
    )
    assert meta.stand == "zuletzt geändert durch Art. 2 G v. 23.7.2026 I Nr. 226"
    a2 = next(
        c for c in out.chunks if c.level == "leaf" and c.anchors.section == "2" and c.anchors.para == "2"
    )
    assert a2.ref_laws == ["BGB"]
    assert all("MIETG" not in c.ref_laws and "MietG" not in c.ref_laws for c in out.chunks)
    assert out.probe.share == 1.0 and out.probe.locator_share == 1.0 and rec.status != "warn"
    assert all(isinstance(v, int | float) for v in rec.output.values())


def test_decision_meta(monkeypatch):
    out, _ = _run(T.DECISION, m.Family.F3, monkeypatch)
    assert (out.meta.court, out.meta.case_no, out.meta.decided_on) == (
        "Bundesfinanzhof",
        "IX R 3/25",
        "2026-03-12",
    )
    assert out.meta.law_abbr is None and not out.probe.applies


def test_probe_low_warns(monkeypatch):
    tree = T.parse(T.norm(T.STATUTE), m.Family.F1)
    chunks = [
        c for c in ck.build_chunks(tree, S, "law") if not (c.level == "leaf" and c.anchors.section == "2")
    ]
    cr = m.ChunkResult(
        chunker=m.Chunker.LAW,
        chunks=chunks,
        coverage=m.CoverageAudit(body_chars=0, covered_chars=0, gap_share=0.0),
    )
    monkeypatch.setattr(pr, "pdf_pages_text", lambda path: tree.doc.text.split(m.PAGE_SEP))
    ctx = m.DocContext(
        source=m.DocSource(document_id="x", scope="library", name="x.pdf", sha256="0", bytes=1),
        pdf=b"",
        pdf_path=Path("x.pdf"),
        workdir=Path("."),
        settings=S,
        job="t",
    )
    rec = StageTimer(6, "metadata")
    md.extract_metadata(ctx, rec, tree, cr)
    assert rec.status == "warn" and "probe_low" in rec.notes
