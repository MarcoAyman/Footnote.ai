"""I7 embed: leaf vectors on this machine (Ollama /api/embed, qwen3-embedding:0.6b, digest-pinned). Owner: P2-C.

Leaves only, in ordinal order. Input per leaf = `chunk.header() + "\\n" + chunk.text`. Native Ollama endpoint with
`truncate: false` and `num_ctx` from settings; a text too long for the window is an error, never a silent cut.
`embed_texts` is shared with the retrieval code (P4), which embeds queries one at a time.
"""

from __future__ import annotations

import time

import httpx
import numpy as np

from footnote.ingest.model import (
    DocContext,
    EmbedDetail,
    EmbedResult,
    IngestError,
    IngestFailure,
    MetadataResult,
)
from footnote.runs.stage import StageTimer
from footnote.settings import Settings, get_settings
from footnote.types import StageStatus

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)

RETRIES = 3
BACKOFF_S = 1.0
HTTP_TIMEOUT_S = 300.0
NORM_TOLERANCE = 1e-3  # |norm - 1| of a normalised output vector


def _client(settings: Settings) -> httpx.Client:
    return httpx.Client(base_url=settings.providers.ollama.native_url, timeout=HTTP_TIMEOUT_S)


def leaf_input(header: str, text: str) -> str:
    """What the embedder sees for one leaf (I7)."""
    return f"{header}\n{text}"


def check_digest(settings: Settings, http: httpx.Client) -> None:
    """`/api/tags` must list the pinned embedder with the pinned digest, else model_unavailable."""
    try:
        resp = http.get("/api/tags")
        resp.raise_for_status()
        models = resp.json().get("models", [])
    except (httpx.HTTPError, ValueError) as exc:
        raise IngestFailure(IngestError.MODEL_UNAVAILABLE) from exc
    want = settings.embedding.model
    for item in models:
        if item.get("name") == want or item.get("model") == want:
            if str(item.get("digest", "")).removeprefix("sha256:") == settings.embedding.digest:
                return
            raise IngestFailure(IngestError.MODEL_UNAVAILABLE)
    raise IngestFailure(IngestError.MODEL_UNAVAILABLE)


def _post_batch(http: httpx.Client, settings: Settings, batch: list[str]) -> list[list[float]]:
    body = {
        "model": settings.embedding.model,
        "input": batch,
        "options": {"num_ctx": settings.embedding.num_ctx},
        "truncate": settings.embedding.truncate,
    }
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            resp = http.post(settings.embedding.endpoint, json=body)
        except httpx.TransportError as exc:
            last = exc
        else:
            if resp.status_code < 400:
                try:
                    return resp.json()["embeddings"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise IngestFailure(IngestError.EMBED_BAD_VECTOR) from exc
            if resp.status_code < 500 and resp.status_code != 429:
                raise IngestFailure(IngestError.MODEL_UNAVAILABLE)
            last = RuntimeError("status")
        if attempt + 1 < RETRIES:
            time.sleep(BACKOFF_S * (attempt + 1))
    raise IngestFailure(IngestError.MODEL_UNAVAILABLE) from last


def _embed_raw(
    texts: list[str], settings: Settings, http: httpx.Client, *, check: bool = True
) -> tuple[np.ndarray, np.ndarray, int]:
    """(normalised float32 vectors, raw norms, batches). Raises IngestFailure on any problem."""
    if check:
        check_digest(settings, http)
    dims = settings.embedding.dims
    size = settings.embedding.batch_size
    out: list[list[float]] = []
    batches = 0
    for i in range(0, len(texts), size):
        got = _post_batch(http, settings, texts[i : i + size])
        batches += 1
        if len(got) != len(texts[i : i + size]):
            raise IngestFailure(IngestError.EMBED_BAD_VECTOR)
        out.extend(got)
    if not out:
        return np.zeros((0, dims), dtype=np.float32), np.zeros(0, dtype=np.float64), 0
    try:
        arr = np.asarray(out, dtype=np.float64)
    except (ValueError, TypeError) as exc:
        raise IngestFailure(IngestError.EMBED_BAD_VECTOR) from exc
    if arr.ndim != 2 or arr.shape[1] != dims or not np.all(np.isfinite(arr)):
        raise IngestFailure(IngestError.EMBED_BAD_VECTOR)
    norms = np.linalg.norm(arr, axis=1)
    if np.any(norms < 1e-9):
        raise IngestFailure(IngestError.EMBED_BAD_VECTOR)
    unit = (arr / norms[:, None]).astype(np.float32)
    after = np.linalg.norm(unit.astype(np.float64), axis=1)
    if np.any(np.abs(after - 1.0) > NORM_TOLERANCE):
        raise IngestFailure(IngestError.EMBED_BAD_VECTOR)
    return unit, norms, batches


def embed_texts(
    texts: list[str], *, settings: Settings | None = None, http: httpx.Client | None = None
) -> np.ndarray:
    """L2-normalised float32 vectors, shape (len(texts), dims). Shared with P4 (one text per call for queries)."""
    s = settings or get_settings()
    own = http is None
    client = http or _client(s)
    try:
        unit, _, _ = _embed_raw(list(texts), s, client)
    finally:
        if own:
            client.close()
    return unit


def embed(ctx: DocContext, rec: StageTimer, meta: MetadataResult) -> EmbedResult:
    """Embed the document's leaves. Not searchable never reaches here (the pipeline skips the stage)."""
    s = ctx.settings
    leaves = sorted((c for c in meta.chunks if c.level == "leaf"), key=lambda c: c.ordinal)
    texts = [leaf_input(c.header(), c.text) for c in leaves]
    rec.input = {"leaves": len(leaves)}
    t0 = time.perf_counter()
    ctx.check_deadline()
    with _client(s) as http:
        unit, norms, batches = _embed_raw(texts, s, http)
    seconds = round(time.perf_counter() - t0, 3)
    rec.output = {"count": int(unit.shape[0]), "batches": batches}
    if not leaves:
        rec.status = StageStatus.WARN
        rec.notes.append("no_leaves")
    detail = EmbedDetail(
        model=s.embedding.model,
        digest=s.embedding.digest,
        count=int(unit.shape[0]),
        batches=batches,
        seconds=seconds,
        norm_min=round(float(norms.min()), 6) if len(norms) else 0.0,
        norm_max=round(float(norms.max()), 6) if len(norms) else 0.0,
        max_input_tokens=max((c.tokens for c in leaves), default=0),
    )
    rec.detail = detail.model_dump(mode="json")
    return EmbedResult(
        model=s.embedding.model,
        digest=s.embedding.digest,
        ordinals=[c.ordinal for c in leaves],
        vectors=unit,
        seconds=0.0,  # wall time lives in the stage record; keeping it out makes the artefact byte-stable
    )
