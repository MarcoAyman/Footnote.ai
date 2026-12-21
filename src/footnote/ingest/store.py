"""I8 encrypt + store: one document atomically (documents, pages, chunks), fingerprint (9.4). Owner: P2-C."""

from __future__ import annotations

from footnote.ingest.model import DocContext, EmbedResult, MetadataResult, StoreResult, TreeResult
from footnote.runs.stage import StageTimer
from footnote.settings import Settings

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def store(
    ctx: DocContext,
    rec: StageTimer,
    tree: TreeResult | None,
    meta: MetadataResult | None,
    emb: EmbedResult | None,
) -> StoreResult:
    """One transaction: library rows replace any earlier rows of the same id; rollback -> IngestFailure(store_failed)
    and no partial rows. tree/meta/emb are None for `searchable = false` documents (row only, `ready`)."""
    raise NotImplementedError("P2-C: store.store")


def is_stored(document_id: str, fingerprint: str | None, settings: Settings) -> bool:
    """Resume check for a library document: its row is `ready` with this fingerprint (else the store reruns)."""
    raise NotImplementedError("P2-C: store.is_stored")


def library_fingerprint(settings: Settings) -> str | None:
    """Index fingerprint (9.4) over every ready library chunk + the embedder digest; written to the run manifest
    and the `runs` row at the end of `ingest library`."""
    raise NotImplementedError("P2-C: store.library_fingerprint")
