"""I7 embed: leaf vectors on this machine (Ollama /api/embed, qwen3-embedding:0.6b, digest-pinned). Owner: P2-C."""

from __future__ import annotations

from footnote.ingest.model import DocContext, EmbedResult, MetadataResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def embed(ctx: DocContext, rec: StageTimer, meta: MetadataResult) -> EmbedResult:
    """Input per leaf = chunk.header() + "\n" + chunk.text; batch embedding.batch_size; truncate false;
    Ollama down / digest mismatch -> IngestFailure(model_unavailable). Not searchable -> 0 vectors."""
    raise NotImplementedError("P2-C: embed.embed")
