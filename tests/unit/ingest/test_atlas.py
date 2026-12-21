"""atlas (I9): file format round trip and determinism of the UMAP fit on identical vectors."""

import json
import struct

import numpy as np
import pytest

from footnote.ingest import atlas
from footnote.types import chunk_display_id


def _input(n=80, dims=24):
    rng = np.random.default_rng(3)
    centres = rng.normal(size=(4, dims)) * 4
    vec = np.vstack([centres[i % 4] + rng.normal(size=dims) * 0.3 for i in range(n)]).astype(np.float32)
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    did = "11111111-2222-3333-4444-555555555555"
    ids = [chunk_display_id(did, i) for i in range(n)]
    fams = [1 + i % 4 for i in range(n)]
    return atlas.AtlasInput(vec, ids, fams, {"11111111": {"doc_key": "A01", "family": "F1"}})


def test_family_code():
    assert [atlas.family_code(x) for x in ["F1", "F12", "F13", "F0", None, "x"]] == [1, 12, 0, 0, 0, 0]


def test_encode_decode_round_trip():
    xy = np.array([[0.5, 0.0], [0.25, 1.0]], dtype=np.float32)
    blob = atlas.encode_atlas(xy, [3, 0], [0, 1])
    assert blob[:4] == b"FNAT" and len(blob) == 16 + 2 * 9
    assert struct.unpack("<HHII", blob[4:16]) == (1, 12, 2, 0)
    got_xy, fam, leaf = atlas.decode_atlas(blob)
    assert got_xy.astype(np.float32).tolist() == xy.tolist()
    assert fam.tolist() == [3, 0] and leaf.tolist() == [0, 1]
    with pytest.raises(ValueError):
        atlas.decode_atlas(blob[:-1])
    with pytest.raises(ValueError):
        atlas.decode_atlas(b"XXXX" + blob[4:])


def test_normalise_xy():
    xy01, bounds = atlas.normalise_xy(np.array([[-2.0, 4.0], [2.0, 8.0], [0.0, 6.0]], dtype=np.float32))
    assert xy01.min() == 0.0 and xy01.max() == 1.0 and xy01[2].tolist() == [0.5, 0.5]
    assert bounds == {"min": [-2.0, 4.0], "max": [2.0, 8.0]}


def test_same_vectors_give_byte_identical_atlas(settings, tmp_path):
    pytest.importorskip("umap", reason="umap-learn is in the ingest extra, not in the CI unit job")
    inp = _input()
    blobs = []
    for run in ("a", "b"):
        reducer, xy = atlas.fit_reducer(inp.vectors, settings)
        blob, _index = atlas.write_files(tmp_path / run, inp, xy, reducer, "run-1", settings)
        blobs.append(blob)
        assert (tmp_path / run / "umap.pkl").stat().st_size > 0
        assert json.loads((tmp_path / run / "atlas.json").read_text())["leaf_ids"] == inp.display_ids
    assert blobs[0] == blobs[1]
    assert (tmp_path / "a" / "atlas.bin").read_bytes() == (tmp_path / "b" / "atlas.bin").read_bytes()
    xy, fam, leaf = atlas.decode_atlas(blobs[0])
    assert xy.shape == (80, 2) and np.isfinite(xy.astype(np.float32)).all()
    assert 0.0 <= float(xy.min()) and float(xy.max()) <= 1.0
    assert leaf.tolist() == list(range(80)) and fam.tolist() == inp.families
