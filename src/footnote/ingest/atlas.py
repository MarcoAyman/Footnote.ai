"""I9 atlas (library only): UMAP 2-D over every library leaf vector. Owner: P2-C.

Reads every searchable library leaf vector from Postgres in (document id, ordinal) order and fits UMAP with a fixed
seed on one thread, so the same vectors give the same bytes. Files in `paths.atlas_dir` (copies in the stage dir):

    atlas.bin   little-endian: 16-byte header b"FNAT" | u16 version (1) | u16 family_count (12) | u32 count |
                u32 reserved (0); then count x float16 x, count x float16 y (both normalised to 0..1),
                count x uint8 family (1..12, 0 unknown), count x uint32 leaf (index into atlas.json "leaf_ids")
    atlas.json  {version, count, families [{id, name}], leaf_ids (display ids), documents {doc8: {doc_key, family}},
                 bounds (the raw UMAP min/max used to normalise), umap params, embed model + digest, run_id}
    umap.pkl    the fitted reducer, so the retrieval code can place a query point (`transform`, then `bounds`)
"""

from __future__ import annotations

import json
import os
import pickle
import re
import struct
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from footnote.ingest.model import AtlasDetail
from footnote.runs.canonical import write_json
from footnote.runs.stage import StageWriter
from footnote.settings import Settings
from footnote.types import chunk_display_id

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)

MAGIC = b"FNAT"
VERSION = 1
FAMILY_COUNT = 12
HEADER = struct.Struct("<4sHHII")
_FAMILY_RE = re.compile(r"^F(\d{1,2})$")


@dataclass
class AtlasInput:
    """Vectors and labels in the fixed order the file uses."""

    vectors: np.ndarray  # (n, dims) float32
    display_ids: list[str]  # "<doc8>:<ordinal5>"
    families: list[int]  # 0..12 per leaf
    documents: dict[str, dict[str, str | None]]  # doc8 -> {doc_key, family}


def family_code(family: str | None) -> int:
    """'F7' -> 7; anything else -> 0 (unknown)."""
    m = _FAMILY_RE.match(family or "")
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 12 else 0


def normalise_xy(xy: np.ndarray) -> tuple[np.ndarray, dict[str, list[float]]]:
    """Scale both axes into 0..1 with one shared min/max per axis. Returns (xy01, bounds)."""
    lo = xy.min(axis=0).astype(np.float64)
    hi = xy.max(axis=0).astype(np.float64)
    span = np.where(hi - lo > 0, hi - lo, 1.0)
    return ((xy - lo) / span).astype(np.float32), {"min": lo.tolist(), "max": hi.tolist()}


def encode_atlas(xy01: np.ndarray, families: list[int], leaf_index: list[int]) -> bytes:
    """The FNAT binary (module docstring); `xy01` is already normalised to 0..1."""
    n = len(xy01)
    return (
        HEADER.pack(MAGIC, VERSION, FAMILY_COUNT, n, 0)
        + np.ascontiguousarray(xy01[:, 0], dtype="<f2").tobytes()
        + np.ascontiguousarray(xy01[:, 1], dtype="<f2").tobytes()
        + np.asarray(families, dtype=np.uint8).tobytes()
        + np.asarray(leaf_index, dtype="<u4").tobytes()
    )


def decode_atlas(blob: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(xy float16 (n, 2), family uint8 (n,), leaf uint32 (n,)). ValueError on a malformed file."""
    if len(blob) < HEADER.size:
        raise ValueError("not an atlas file")
    magic, version, _fam, n, _res = HEADER.unpack_from(blob)
    if magic != MAGIC or version != VERSION:
        raise ValueError("not an atlas file")
    if len(blob) != HEADER.size + n * (2 + 2 + 1 + 4):
        raise ValueError("atlas size mismatch")
    off = HEADER.size
    x = np.frombuffer(blob, dtype="<f2", count=n, offset=off)
    y = np.frombuffer(blob, dtype="<f2", count=n, offset=off + 2 * n)
    fam = np.frombuffer(blob, dtype=np.uint8, count=n, offset=off + 4 * n)
    leaf = np.frombuffer(blob, dtype="<u4", count=n, offset=off + 5 * n)
    return np.stack([x, y], axis=1), fam, leaf


def fit_reducer(vectors: np.ndarray, settings: Settings):
    """UMAP (2-D, cosine, fixed seed, one thread). Returns (reducer, xy float32)."""
    import umap

    ing = settings.ingest
    reducer = umap.UMAP(
        n_components=2,
        n_neighbors=min(ing.atlas_n_neighbors, max(2, len(vectors) - 1)),
        min_dist=ing.atlas_min_dist,
        metric=ing.atlas_metric,
        random_state=ing.atlas_random_state,
        n_jobs=ing.atlas_n_jobs,
        compatibility_layout=True,  # pin the 0.5.x pipeline: the default changes in a later UMAP release
    )
    xy = reducer.fit_transform(vectors)
    return reducer, np.asarray(xy, dtype=np.float32)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_files(
    out_dir: Path,
    inp: AtlasInput,
    xy: np.ndarray,
    reducer: object | None,
    run_id: str,
    settings: Settings,
) -> tuple[bytes, dict]:
    """Write atlas.bin, atlas.json and (when given) umap.pkl to `out_dir`. Returns (bin bytes, sidecar)."""
    xy01, bounds = normalise_xy(xy)
    blob = encode_atlas(xy01, inp.families, list(range(len(inp.display_ids))))
    ing = settings.ingest
    sidecar = {
        "version": VERSION,
        "count": len(inp.display_ids),
        "families": [{"id": i, "name": f"F{i}"} for i in range(1, FAMILY_COUNT + 1)],
        "leaf_ids": inp.display_ids,
        "documents": inp.documents,
        "bounds": bounds,
        "umap": {
            "n_components": 2,
            "n_neighbors": ing.atlas_n_neighbors,
            "min_dist": ing.atlas_min_dist,
            "metric": ing.atlas_metric,
            "random_state": ing.atlas_random_state,
        },
        "embed": {"model": settings.embedding.model, "digest": settings.embedding.digest},
        "run_id": run_id,
    }
    _write_atomic(out_dir / "atlas.bin", blob)
    write_json(out_dir / "atlas.json", sidecar)
    if reducer is not None:
        _write_atomic(out_dir / "umap.pkl", pickle.dumps(reducer, protocol=pickle.HIGHEST_PROTOCOL))
    return blob, sidecar


def load_input(run_dir: Path) -> AtlasInput:
    """All searchable library leaf vectors from Postgres, sorted (document_id, ordinal)."""
    from footnote.db.pool import connection

    ids: list[str] = []
    fams: list[int] = []
    rows: list[np.ndarray] = []
    docs: dict[str, dict[str, str | None]] = {}
    keys_by_id = _doc_keys(run_dir)
    with connection() as conn, conn.cursor(name="atlas_leaves") as cur:
        cur.execute(
            "SELECT c.document_id, c.ordinal, c.embedding::text, d.family "
            "FROM chunks c JOIN documents d ON d.id = c.document_id "
            "WHERE d.scope = 'library' AND d.status = 'ready' AND d.searchable AND c.level = 'leaf' "
            "AND c.embedding IS NOT NULL ORDER BY c.document_id, c.ordinal"
        )
        for did, ordinal, text, family in cur:
            display = chunk_display_id(did, ordinal)
            ids.append(display)
            fams.append(family_code(family))
            rows.append(np.array(text.strip("[]").split(","), dtype=np.float32))
            docs.setdefault(display[:8], {"doc_key": keys_by_id.get(str(did)), "family": family})
    vectors = np.vstack(rows) if rows else np.zeros((0, 0), dtype=np.float32)
    return AtlasInput(vectors, ids, fams, dict(sorted(docs.items())))


def _doc_keys(run_dir: Path) -> dict[str, str | None]:
    """document uuid -> manifest doc key, from the run's source.json files (empty when absent)."""
    out: dict[str, str | None] = {}
    for p in (run_dir / "docs").glob("*/source.json"):
        try:
            src = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out[str(src.get("document_id"))] = src.get("doc_key")
    return out


def build_atlas(run_dir: Path, rec: StageWriter, settings: Settings) -> None:
    """Reads library leaf vectors from Postgres, writes atlas.bin + atlas_index.json + umap.pkl to paths.atlas_dir
    and copies of atlas.bin and atlas.json into the stage directory. A failure never fails the ingest (the caller suppresses)."""
    t0 = time.perf_counter()
    inp = load_input(run_dir)
    n = len(inp.display_ids)
    rec.input = {"leaves": n}
    if n < 3:
        rec.notes.append("too_few_vectors")
        return
    reducer, xy = fit_reducer(inp.vectors, settings)
    out_dir = settings.resolve(settings.paths.atlas_dir)
    write_files(out_dir, inp, xy, reducer, run_dir.name, settings)
    blob, _ = write_files(rec.dir, inp, xy, None, run_dir.name, settings)
    ing = settings.ingest
    rec.output = {"points": n, "documents": len(inp.documents), "atlas_bytes": len(blob)}
    rec.detail = AtlasDetail(
        points=n,
        documents=len(inp.documents),
        seconds=round(time.perf_counter() - t0, 3),
        random_state=ing.atlas_random_state,
        n_neighbors=ing.atlas_n_neighbors,
        min_dist=ing.atlas_min_dist,
    ).model_dump(mode="json")
