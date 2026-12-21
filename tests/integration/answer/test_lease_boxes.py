"""Verify + boxes on the synthetic lease: pages and word boxes stored as ingest stores them (pages.boxes_enc)."""

from __future__ import annotations

from footnote.answer import render as R
from footnote.answer import verify as V
from footnote.retrieve.model import AnswerCitation, AnswerSentence, ModelAnswer, Passage

from .conftest import LEASE


def _store_pages(conn, keys, tree) -> object:
    from footnote.db.repos import documents as doc_repo

    row = doc_repo.insert_library(
        conn, keys=keys, file_bytes=LEASE.read_bytes(), name="lease.pdf", title="Lease"
    )
    doc = tree.doc
    pages = [
        doc_repo.PageIn(
            page=sp.page,
            lane=sp.lane.value,
            text=doc.text[sp.char_start : sp.char_end],
            printed_page=sp.printed_page,
            width=sp.width,
            height=sp.height,
            boxes=list(sp.words) or None,
        )
        for sp in doc.page_map.spans
    ]
    doc_repo.insert_pages(conn, dek=keys.dek(row.key_id), document_id=row.id, pages=pages)
    return row


def documents_pages_meta(conn, did, keys):
    from footnote.api.routes import pages as P

    p = P.documents.get_page(conn, did, 2, keys=keys)
    return type("M", (), {"width": p.width or P.DEFAULT_SIZE[0], "height": p.height or P.DEFAULT_SIZE[1]})


def _passage(row, chunk) -> Passage:
    cid = f"{row.id.hex[:8]}:{chunk.ordinal:05d}"
    return Passage(
        label="S1",
        chunk_id=cid,
        leaf_ids=[cid],
        document_id=row.id,
        level="leaf",
        text=chunk.text,
        char_start=chunk.char_start,
        char_end=chunk.char_end,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        printed_page=chunk.printed_page,
        anchor_label=chunk.anchors.label,
        title="Lease",
        file="lease.pdf",
        tokens=chunk.tokens,
        fused_rank=1,
    )


def test_lease_quote_verified_with_word_boxes(db_settings, keys, lease_stages):
    from footnote.db.pool import get_pool

    tree, chunks = lease_stages[4], lease_stages[5]
    doc = tree.doc
    leaf = next(
        c for c in chunks.chunks if c.level == "leaf" and c.anchors.section == "4" and c.anchors.para == "1"
    )
    words = leaf.text.split()
    quote = " ".join(words[: min(len(words), 24)])  # typed on one line: the leaf's line breaks are gone
    V.clear_page_cache()
    with get_pool().connection() as conn:
        row = _store_pages(conn, keys, tree)
        conn.commit()
        assert V.page_starts(conn, row.id, keys=keys) == [sp.char_start for sp in doc.page_map.spans]
        p = _passage(row, leaf)
        ans = ModelAnswer(
            status="answered",
            language="de",
            sentences=[AnswerSentence(text="Kündigungsfrist.", cites=[1])],
            citations=[AnswerCitation(n=1, source="S1", quote=quote)],
        )
        checks, sentences = V.verify(ans, [p], min_quote_words=6, leaf_texts={})
        [c] = checks
        assert c.code is None and sentences[0].backed
        assert V.normalise(doc.text[c.char_start : c.char_end])[0] == V.normalise(quote)[0]
        assert c.page == doc.page_map.page_of(c.char_start) == 2
        per_page, precision = V.quote_boxes(conn, row.id, c.char_start, c.char_end, keys=keys)
        assert precision == "word" and set(per_page) == {2}
        lines = doc.text[c.char_start : c.char_end].count("\n") + 1
        assert lines >= 2 and len(per_page[2]) == lines  # the quote crosses a line break: one box per line
        for b in per_page[2]:
            assert 0 <= b.x <= 1 and 0 <= b.y <= 1 and 0 < b.w <= 1 and 0 < b.h <= 1
            assert b.x + b.w <= 1 and b.y + b.h <= 1
        # regression: the lease has no MediaBox/CropBox, so the page size must be the real A4 (not Letter 612x792)
        sp2 = doc.page_map.spans[1]
        assert abs(sp2.width - 595) <= 1 and abs(sp2.height - 842) <= 1
        meta = documents_pages_meta(conn, row.id, keys)
        assert abs(meta.width - 595) <= 1 and abs(meta.height - 842) <= 1
        import pypdfium2 as pdfium

        page = pdfium.PdfDocument(LEASE.read_bytes())[1]
        tp = page.get_textpage()
        first = quote.split()[0]
        idx, _n = tp.search(first).get_next()
        _l, bot, _r, top = tp.get_charbox(idx)  # first hit on page 2: pdf points, bottom-left origin
        y_top, y_bot = 842 - top, 842 - bot
        b0 = per_page[2][0]
        assert y_top - 3 <= b0.y * 842 <= y_bot + 3, (b0.y * 842, y_top, y_bot)
        checked, boxes = V.attach_boxes(conn, checks, [p], keys=keys)
        assert checked[0].box_precision == "word" and checked[0].boxes == lines
        _text, _unbacked, renumber = R.render_answer(sentences, checked, language="de", prompts={})
        [cite] = R.citations(checked, renumber, [p], boxes=boxes, top_score=None)
        assert cite.box_precision == "word" and cite.boxes == per_page[2] and cite.page == 2
        assert all(b.page == 2 for b in cite.boxes)
        # a quote across the page break gets boxes on both pages, each tagged with its page
        s1, s2 = doc.page_map.spans[0], doc.page_map.spans[1]
        cross = checks[0].model_copy(update={"char_start": s1.char_end - 20, "char_end": s2.char_start + 20})
        [crossed], cross_boxes = V.attach_boxes(conn, [cross], [p], keys=keys)
        pages = [b.page for b in cross_boxes[1]]
        assert crossed.box_precision == "word" and pages == sorted(pages) and set(pages) == {1, 2}
        assert V.normalise(cite.quote)[0] == V.normalise(quote)[0]
        conn.rollback()
        conn.execute("DELETE FROM documents WHERE id = %s", (row.id,))
        conn.commit()
