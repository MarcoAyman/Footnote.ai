"""I9 atlas (library only): UMAP 2-D over every library leaf vector. Owner: P2-C."""

from __future__ import annotations

from pathlib import Path

from footnote.runs.stage import StageWriter
from footnote.settings import Settings

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def build_atlas(run_dir: Path, rec: StageWriter, settings: Settings) -> None:
    """Reads library leaf vectors from Postgres, writes atlas.bin + atlas_index.json + umap.pkl to paths.atlas_dir
    and rec.detail = AtlasDetail(...). A failure skips the atlas, never the ingest."""
    raise NotImplementedError("P2-C: atlas.build_atlas")
