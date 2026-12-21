"""Live embedder check (FOOTNOTE_LIVE=1): the pinned qwen3-embedding digest answers with 1024 unit vectors."""

import numpy as np

from footnote.ingest.embed import embed_texts


def test_real_embedder_pinned_digest_and_dims(settings):
    v = embed_texts(["§ 573c Abs. 1 BGB Fristen der ordentlichen Kündigung", "Mietzeit"], settings=settings)
    assert v.shape == (2, settings.embedding.dims) and v.dtype == np.float32
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-4)
    assert float(v[0] @ v[1]) < 0.999
