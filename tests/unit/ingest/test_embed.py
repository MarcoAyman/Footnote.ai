"""embed (I7): batching, digest pin, vector checks and the exact request body, against a mocked Ollama."""

import json

import httpx
import numpy as np
import pytest
import respx

from footnote.ingest import embed as emb
from footnote.ingest import model as m
from footnote.runs.stage import StageTimer

BASE = "http://127.0.0.1:11434"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(emb.time, "sleep", lambda s: None)


def _tags(settings, digest=None):
    return httpx.Response(
        200,
        json={"models": [{"name": settings.embedding.model, "digest": digest or settings.embedding.digest}]},
    )


def _vec_response(settings, scale=2.0, dims=None):
    d = dims or settings.embedding.dims

    def handler(request):
        n = len(json.loads(request.content)["input"])
        rows = [[scale] + [0.0] * (d - 1) for _ in range(n)]
        return httpx.Response(200, json={"embeddings": rows})

    return handler


def _chunk(i, level="leaf", text="Text"):
    return m.Chunk(
        ordinal=i,
        level=level,
        kind=m.ChunkKind.LAW_PARA,
        text=f"{text} {i}",
        trail=["BGB", "§ 1"],
        char_start=0,
        char_end=5,
        page_start=1,
        page_end=1,
        tokens=7,
    )


def _ctx(settings, tmp_path):
    src = m.DocSource(document_id="x", scope="library", name="a.pdf", sha256="0" * 64, bytes=1)
    return m.DocContext(
        source=src, pdf=b"", pdf_path=tmp_path / "a.pdf", workdir=tmp_path, settings=settings, job="t"
    )


def _meta(chunks):
    return m.MetadataResult(meta=m.DocMeta(), chunks=chunks, probe=m.ProbeResult(applies=False))


@respx.mock
def test_batches_exact_body_and_normalised(settings, tmp_path):
    s = settings
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(s))
    route = respx.post(f"{BASE}/api/embed").mock(side_effect=_vec_response(s))
    n = s.embedding.batch_size * 2 + 3
    chunks = [_chunk(i) for i in range(n)] + [_chunk(n, level="parent")]
    rec = StageTimer(7, "embed")
    with rec:
        out = emb.embed(_ctx(s, tmp_path), rec, _meta(chunks))
    assert route.call_count == 3
    first = json.loads(route.calls[0].request.content)
    assert first["model"] == s.embedding.model
    assert first["truncate"] is False
    assert first["options"] == {"num_ctx": 8192}
    assert first["input"][0] == "BGB › § 1\nText 0"
    assert len(first["input"]) == s.embedding.batch_size
    assert out.ordinals == list(range(n))  # leaves only, parent skipped
    assert out.vectors.shape == (n, s.embedding.dims) and out.vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(out.vectors, axis=1), 1.0, atol=1e-6)
    assert rec.detail["norm_min"] == rec.detail["norm_max"] == 2.0 and rec.detail["batches"] == 3


@respx.mock
def test_digest_mismatch_is_model_unavailable(settings, tmp_path):
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(settings, digest="f" * 64))
    rec = StageTimer(7, "embed")
    with pytest.raises(m.IngestFailure) as exc, rec:
        emb.embed(_ctx(settings, tmp_path), rec, _meta([_chunk(0)]))
    assert exc.value.code is m.IngestError.MODEL_UNAVAILABLE


@respx.mock
def test_model_missing_is_model_unavailable(settings):
    respx.get(f"{BASE}/api/tags").mock(return_value=httpx.Response(200, json={"models": []}))
    with pytest.raises(m.IngestFailure) as exc:
        emb.embed_texts(["a"], settings=settings)
    assert exc.value.code is m.IngestError.MODEL_UNAVAILABLE


@respx.mock
def test_ollama_down_after_retries_is_model_unavailable(settings):
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(settings))
    route = respx.post(f"{BASE}/api/embed").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(m.IngestFailure) as exc:
        emb.embed_texts(["a"], settings=settings)
    assert exc.value.code is m.IngestError.MODEL_UNAVAILABLE
    assert route.call_count == emb.RETRIES


@respx.mock
def test_server_error_then_success_retries(settings):
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(settings))
    ok = _vec_response(settings)
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] == 1 else ok(request)

    respx.post(f"{BASE}/api/embed").mock(side_effect=flaky)
    assert emb.embed_texts(["a"], settings=settings).shape == (1, settings.embedding.dims)


@respx.mock
@pytest.mark.parametrize("kind", ["dims", "nan", "zero", "count"])
def test_bad_vectors_are_embed_bad_vector(settings, kind):
    d = settings.embedding.dims
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(settings))
    row = {
        "dims": [1.0] * (d - 1),
        "nan": [float("nan")] + [0.0] * (d - 1),
        "zero": [0.0] * d,
        "count": [1.0] * d,
    }[kind]
    rows = [row, row] if kind == "count" else [row]
    respx.post(f"{BASE}/api/embed").mock(
        side_effect=lambda r: httpx.Response(200, content=json.dumps({"embeddings": rows}).encode())
    )
    with pytest.raises(m.IngestFailure) as exc:
        emb.embed_texts(["a"], settings=settings)
    assert exc.value.code is m.IngestError.EMBED_BAD_VECTOR


@respx.mock
def test_empty_input_makes_no_request_for_vectors(settings):
    respx.get(f"{BASE}/api/tags").mock(return_value=_tags(settings))
    route = respx.post(f"{BASE}/api/embed")
    assert emb.embed_texts([], settings=settings).shape == (0, settings.embedding.dims)
    assert not route.called
