"""Ingestion interfaces (offset convention, stage table, codes)."""

import importlib
import inspect

from footnote.ingest import model as m
from footnote.types import stage_dir_name


def _el(page, order, text, words=()):
    return m.Element(
        page=page,
        order=order,
        kind=m.ElementKind.TEXT,
        text=text,
        bbox=(0, 0, 1, 1),
        lane=m.Lane.TEXT,
        words=[m.WordBox(start=s, end=e, box=(s, 0, e, 1)) for s, e in words],
    )


def test_assemble_offsets_and_page_map():
    pages = [
        m.PageGeom(page=1, width=595, height=842, lane=m.Lane.TEXT),
        m.PageGeom(page=2, width=595, height=842, lane=m.Lane.OCR),
    ]
    norm = m.NormaliseResult(
        pages=pages,
        elements=[
            _el(2, 0, "Abs. 4"),
            _el(1, 1, "(1) Text", [(4, 8)]),
            _el(1, 0, "§ 573c", [(0, 1), (2, 6)]),
        ],
        printed_pages={1: "178", 2: None},
    )
    doc = m.assemble(norm)
    assert doc.text == "§ 573c\n(1) Text\fAbs. 4"
    s1, s2 = doc.page_map.spans
    assert (s1.char_start, s1.char_end, s2.char_start, s2.char_end) == (0, 15, 16, 22)
    assert s1.words == [(0, 1, 0, 0, 1, 1), (2, 6, 2, 0, 6, 1), (11, 15, 4, 0, 8, 1)]
    assert doc.text[s1.char_start + 11 : s1.char_start + 15] == "Text"
    assert doc.page_map.page_of(0) == 1 and doc.page_map.page_of(15) == 1 and doc.page_map.page_of(16) == 2
    assert doc.page_map.pages_for(7, 22) == (1, 2)
    assert doc.page_map.printed(1) == "178" and s2.lane is m.Lane.OCR


def test_stage_table_is_ordered_and_targets_exist():
    assert [s.index for s in m.STAGES] == list(range(10))
    for spec in m.STAGES:
        stage_dir_name(spec.index, spec.name)  # valid kebab name
        assert all(d < spec.index for d in spec.deps)
        if spec.scope == "doc":
            mod_name, func = spec.target.split(":")
            mod = importlib.import_module(mod_name)
            params = list(inspect.signature(getattr(mod, func)).parameters)
            assert params[:2] == ["ctx", "rec"] and len(params) == 2 + len(spec.deps)
            assert isinstance(mod.STAGE_VERSION, int)
    assert set(m.ARTEFACT_TYPES) == {s.index for s in m.DOC_STAGES}


def test_families_and_codes_are_complete():
    assert set(m.FAMILY_CHUNKER) == set(m.Family) == set(m.FAMILY_KIND)
    assert m.warning_counts(["coverage_gap", "exception:KeyError", "probe_low:3", "coverage_gap"]) == {
        "coverage_gap": 2,
        "probe_low": 1,
    }
    assert str(m.IngestFailure(m.IngestError.TIME_LIMIT)) == "time_limit"


def test_leaf_max_plus_header_fits_the_embedder(settings):
    c = settings.chunking
    header_budget = 512  # trail headers are short; the chunk tests assert the real maximum
    assert (
        c.leaf_hard_max_tokens * settings.memory.estimate_factor + header_budget
        <= c.header_plus_leaf_max_tokens
    )
    assert c.header_plus_leaf_max_tokens < settings.embedding.num_ctx
    assert c.leaf_split_tokens < c.leaf_hard_max_tokens and c.parent_cap_tokens < c.leaf_hard_max_tokens


def test_library_manifest_families(settings):
    from footnote.ingest.library import library_docs

    docs = library_docs(settings)
    assert len(docs) == 100 and all(d.source.family is not None for d in docs)
    unsearchable = {d.source.doc_key: d.source.unsearchable_reason for d in docs if not d.source.searchable}
    assert unsearchable == {
        "B29": m.UnsearchableReason.PII,
        "C08": m.UnsearchableReason.HANDWRITING,
        "C20": m.UnsearchableReason.HANDWRITING,
    }
    a01 = next(d for d in docs if d.source.doc_key == "A01")
    assert a01.source.family is m.Family.F1 and a01.source.rel_path.startswith("DE/")
    assert len(library_docs(settings, only={"A01", "A14"})) == 2
