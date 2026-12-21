"""Pipeline: stage order, resume by fingerprint, failure codes, unsearchable documents (fake stages)."""

import numpy as np
import pytest

from footnote.ingest import model as m
from footnote.ingest import pipeline as p
from footnote.types import StageRecord


def _arts():
    empty_doc = m.DocText(text="", page_map=m.PageMap(spans=[]))
    return {
        1: m.TriageResult(pages=[], lanes={}),
        2: m.ConvertResult(pages=[], elements=[]),
        3: m.NormaliseResult(pages=[], elements=[], printed_pages={}),
        4: m.TreeResult(doc=empty_doc, nodes=[], family=None, language="de", numbered=False),
        5: m.ChunkResult(
            chunker=m.Chunker.LAW,
            chunks=[],
            coverage=m.CoverageAudit(body_chars=0, covered_chars=0, gap_share=0.0),
        ),
        6: m.MetadataResult(meta=m.DocMeta(), chunks=[], probe=m.ProbeResult(applies=False)),
        7: m.EmbedResult(model="e", digest="d", ordinals=[0], vectors=np.ones((1, 4), dtype=np.float32)),
        8: m.StoreResult(
            document_id="x", status="ready", searchable=True, pages=0, leaves=0, parents=0, fingerprint="f"
        ),
    }


class Fakes:
    def __init__(self):
        self.calls: list[str] = []
        self.versions = {s.name: 1 for s in m.DOC_STAGES}
        self.fail: dict[str, Exception] = {}
        self.override: dict[str, object] = {}
        arts = _arts()
        self.fns = {s.target: self._fn(s, arts[s.index]) for s in m.DOC_STAGES}

    def _fn(self, spec, art):
        def fn(ctx, rec, *deps):
            assert len(deps) == len(spec.deps)
            self.calls.append(spec.name)
            if spec.name in self.fail:
                raise self.fail[spec.name]
            rec.output["n"] = 1
            return self.override.get(spec.name, art)

        return fn

    def resolve(self, target):
        name = next(s.name for s in m.DOC_STAGES if s.target == target)
        return self.fns[target], self.versions[name]


@pytest.fixture
def doc(tmp_path, settings, monkeypatch):
    from footnote.ingest import store

    monkeypatch.setattr(store, "is_stored", lambda did, fp, s: True)
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.7 fake")

    def make(searchable=True):
        src = m.DocSource(
            document_id="00000000-0000-0000-0000-000000000001",
            scope="library",
            name="x.pdf",
            sha256="a" * 64,
            bytes=13,
            doc_key="X01",
            searchable=searchable,
            unsearchable_reason=None if searchable else m.UnsearchableReason.PII,
        )
        run_dir = tmp_path / "run"
        ctx = m.DocContext(
            source=src,
            pdf=pdf.read_bytes(),
            pdf_path=pdf,
            workdir=tmp_path,
            settings=settings,
            job="x01-test",
            run_dir=run_dir,
        )
        return ctx, p.FileSink(run_dir, src, settings)

    return make


def test_runs_every_stage_then_resumes_everything(doc):
    f = Fakes()
    ctx, sink = doc()
    out = p.run_document(ctx, sink, config="c1", resolve=f.resolve)
    assert out.status == "ready" and f.calls == [s.name for s in m.DOC_STAGES]
    rec = StageRecord.model_validate_json((sink.doc_dir / "stage5.json").read_text())
    assert rec.input["fingerprint"] and rec.output["fingerprint"] and rec.output["n"] == 1
    assert (sink.doc_dir / "art" / "stage7-embed.npy").is_file()

    f.calls.clear()
    out = p.run_document(*doc(), config="c1", resolve=f.resolve)
    assert f.calls == [] and out.resumed == [s.name for s in m.DOC_STAGES] and out.status == "ready"


def test_version_bump_or_config_change_reruns_downstream(doc):
    f = Fakes()
    p.run_document(*doc(), config="c1", resolve=f.resolve)
    f.calls.clear()
    f.versions["chunk"] = 2  # same output -> downstream stays resumed (content-addressed)
    out = p.run_document(*doc(), config="c1", resolve=f.resolve)
    assert f.calls == ["chunk"] and len(out.resumed) == 7
    f.calls.clear()
    f.versions["chunk"] = 3
    f.override["chunk"] = _arts()[5].model_copy(update={"chunker": m.Chunker.GENERIC})
    out = p.run_document(*doc(), config="c1", resolve=f.resolve)
    # chunk changed -> metadata reruns; its (fake) output is unchanged -> embed and store stay resumed
    assert f.calls == ["chunk", "metadata"]
    assert out.resumed == ["triage", "convert", "normalise", "tree", "embed", "store"]
    f.calls.clear()
    p.run_document(*doc(), config="c2", resolve=f.resolve)
    assert len(f.calls) == 8


def test_until_stops_early_as_partial(doc):
    f = Fakes()
    out = p.run_document(*doc(), config="c1", until="tree", resolve=f.resolve)
    assert out.status == "partial" and f.calls == ["triage", "convert", "normalise", "tree"]


def test_failure_codes_never_carry_the_message(doc):
    f = Fakes()
    f.fail["chunk"] = m.IngestFailure(m.IngestError.LEAF_OVER_MAX)
    ctx, sink = doc()
    out = p.run_document(ctx, sink, config="c1", resolve=f.resolve)
    assert (out.status, out.error_code, out.failed_stage) == ("failed", "leaf_over_max", "chunk")
    assert "metadata" not in f.calls

    f2 = Fakes()
    f2.fail["tree"] = RuntimeError("Kündigungsfrist secret text")
    out = p.run_document(*doc(), config="c2", resolve=f2.resolve)
    assert out.error_code == "internal_error"
    raw = (sink.doc_dir / "stage4.json").read_text()
    assert "secret" not in raw and "exception:RuntimeError" in raw and '"failed"' in raw


def test_unsearchable_runs_triage_and_store_only(doc):
    f = Fakes()
    ctx, sink = doc(searchable=False)
    out = p.run_document(ctx, sink, config="c1", resolve=f.resolve)
    assert f.calls == ["triage", "store"] and out.status == "ready" and not out.searchable
    rec = StageRecord.model_validate_json((sink.doc_dir / "stage5.json").read_text())
    assert rec.status == "skipped" and rec.notes == ["not_searchable"]


def test_stub_stage_fails_as_internal_error(doc):
    # every real stage has landed: a fake stage still raising the stub's NotImplementedError stands in for one
    f = Fakes()
    f.fail["triage"] = NotImplementedError("stub body with Kündigungsfrist text")
    ctx, sink = doc()
    out = p.run_document(ctx, sink, config="c1", resolve=f.resolve)
    assert (out.status, out.failed_stage, out.error_code) == ("failed", "triage", "internal_error")
    assert f.calls == ["triage"]
    raw = (sink.doc_dir / "stage1.json").read_text()
    assert "exception:NotImplementedError" in raw and "Kündigungsfrist" not in raw


def test_real_triage_on_a_broken_pdf_fails_with_its_code(doc):
    out = p.run_document(*doc(), config="c1")
    assert (out.status, out.failed_stage, out.error_code) == ("failed", "triage", "pdf_broken")
