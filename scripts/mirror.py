#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Build the deterministic corpus mirror data/blobs/footnote-corpus-de-v1.tar.zst.

Contains every manifest row with redistributable in {yes, open-licence}, stored
under its manifest path, plus NOTICE.md at the archive root. Entries are sorted,
mtime 0, uid/gid 0, owner names empty, so the same inputs give the same bytes.
Needs the `zstd` CLI. Writes data/manifest/mirror.json.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "manifest" / "corpus_de.csv"
NOTICE = ROOT / "data" / "NOTICE.md"
CORPUS = ROOT / "data" / "corpus"
NAME = "footnote-corpus-de-v1.tar.zst"
OUT = ROOT / "data" / "blobs" / NAME
INFO = ROOT / "data" / "manifest" / "mirror.json"


class Mirror:
    """Builds the tarball and its metadata record."""

    @staticmethod
    def sha256(p: Path) -> str:
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _info(name: str, size: int) -> tarfile.TarInfo:
        ti = tarfile.TarInfo(name)
        ti.size, ti.mtime, ti.mode = size, 0, 0o644
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        return ti

    def build(self) -> dict:
        with MANIFEST.open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["redistributable"] in ("yes", "open-licence")]
        rows.sort(key=lambda r: r["path"])
        raw = io.BytesIO()
        # format=GNU_FORMAT keeps headers simple and stable (no pax time headers)
        with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
            data = NOTICE.read_bytes()
            tar.addfile(self._info("NOTICE.md", len(data)), io.BytesIO(data))
            for r in rows:
                p = CORPUS / r["path"]
                with p.open("rb") as fh:
                    tar.addfile(self._info(r["path"], p.stat().st_size), fh)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        # fixed zstd settings, single thread, no checksum-free variance
        res = subprocess.run(
            ["zstd", "-q", "-19", "--no-progress", "-T1", "-c"],
            input=raw.getvalue(),
            capture_output=True,
            check=True,
        )
        OUT.write_bytes(res.stdout)
        info = {
            "name": NAME,
            "sha256": self.sha256(OUT),
            "bytes": OUT.stat().st_size,
            "file_count": len(rows),
            "files": [r["doc_id"] for r in rows],
            "built_from_manifest_sha256": self.sha256(MANIFEST),
        }
        INFO.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        return info


if __name__ == "__main__":
    i = Mirror().build()
    print(i["name"], i["sha256"], i["bytes"], i["file_count"])
