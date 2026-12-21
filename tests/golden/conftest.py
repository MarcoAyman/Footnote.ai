"""Golden ingestion fixtures: run the real stages on committed samples (CI text lane) or the local corpus.

`golden(ref, until)` ingests one document into a temp run (FileSink) and returns {stage index: artefact}. Results
are cached per (ref, until) for the session, so the BGB (490 pages) is converted once per test run.
"""

from pathlib import Path

import pytest

from footnote.ingest import model as m
from footnote.ingest import pipeline as p
from footnote.ingest.library import library_docs
from footnote.ingest.tmp import shm_workdir

ROOT = Path(__file__).resolve().parents[2]
A01 = ROOT / "data" / "samples" / "A01_bgb.pdf"
LEASE = ROOT / "data" / "samples" / "Mietvertrag_Mueller.pdf"


@pytest.fixture(scope="session")
def golden(tmp_path_factory):
    from footnote.settings import get_settings

    cache: dict[tuple[str, str], dict[int, object]] = {}
    settings = get_settings()

    def run(ref: str, until: str = "metadata") -> dict[int, object]:
        if (ref, until) in cache:
            return cache[(ref, until)]
        docs = library_docs(settings, only={ref})
        if docs and docs[0].source.fetch is not m.FetchState.MISSING:
            doc = docs[0]
        elif Path(ref).is_file():
            doc = p.adhoc_doc(Path(ref), settings)
            if ref == str(A01):  # the committed sample is the manifest's A01 bytes: keep its family
                doc.source.family, doc.source.doc_key = m.Family.F1, "A01"
        else:
            pytest.skip(f"{ref} not available (corpus not fetched)")
        run_dir = tmp_path_factory.mktemp("golden")
        sink = p.FileSink(run_dir, doc.source, settings)
        with shm_workdir(f"golden-{len(cache)}") as wd:
            ctx = m.DocContext(
                source=doc.source,
                pdf=doc.path.read_bytes(),
                pdf_path=doc.path,
                workdir=wd,
                settings=settings,
                job="golden",
                run_dir=run_dir,
            )
            out = p.run_document(ctx, sink, config="golden", until=until)
        assert out.status != "failed", f"{out.failed_stage}:{out.error_code}"
        arts = {s.index: sink._read(s) for s in m.DOC_STAGES if s.index <= m.STAGE_BY_NAME[until].index}
        cache[(ref, until)] = arts
        return arts

    return run


def leaf(chunks, **anchors):
    """The single leaf whose anchors match (e.g. section="573c", para="1")."""
    hits = [
        c for c in chunks if c.level == "leaf" and all(getattr(c.anchors, k) == v for k, v in anchors.items())
    ]
    assert len(hits) >= 1, f"no leaf with {anchors}"
    return hits[0]
