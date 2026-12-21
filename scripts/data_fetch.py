#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch and verify the German corpus described by data/manifest/corpus_de.csv.

  data_fetch.py fetch  [--src DIR]            copy from DIR/<path>, else download direct rows, then verify
  data_fetch.py verify [--src DIR] [--remote] print ok|drift|missing per file and "N/100 ok"

DIR is a dataset root that contains DE/... . Files land in data/corpus/<path>.
--remote GETs every download_url (one request per second, generic user agent)
and records the result in data/manifest/remote_check.json.
Exit code is 1 unless every file is ok.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "manifest" / "corpus_de.csv"
CORPUS = ROOT / "data" / "corpus"
REMOTE_JSON = ROOT / "data" / "manifest" / "remote_check.json"
UA = "footnote-data-check/0.1"
DELAY = 1.0  # seconds between requests to the same kind of source


class Corpus:
    """Reads the manifest and performs fetch / verify operations."""

    def __init__(self) -> None:
        with MANIFEST.open(encoding="utf-8", newline="") as f:
            self.rows = list(csv.DictReader(f))

    @staticmethod
    def sha256_file(p: Path) -> str:
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def download(url: str, dest: Path) -> bool:
        """Download url to dest (atomic). Returns True on HTTP success."""
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        tmp = dest.with_suffix(dest.suffix + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as out:
                shutil.copyfileobj(r, out)
            tmp.replace(dest)
            return True
        except (urllib.error.URLError, OSError, TimeoutError):
            tmp.unlink(missing_ok=True)
            return False

    def status(self, row: dict, base: Path = CORPUS) -> str:
        p = base / row["path"]
        if not p.is_file():
            return "missing"
        return "ok" if self.sha256_file(p) == row["sha256"] else "drift"

    def fetch(self, src: Path | None) -> None:
        for row in self.rows:
            dest = CORPUS / row["path"]
            if dest.is_file() and self.status(row) == "ok":
                continue
            if src is not None and (src / row["path"]).is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src / row["path"], dest)
            elif row["fetch_kind"] == "direct" and row["download_url"]:
                print(f"download {row['doc_id']}", file=sys.stderr)
                self.download(row["download_url"], dest)
                time.sleep(DELAY)

    def verify(self, src: Path | None, remote: bool) -> int:
        ok = 0
        for row in self.rows:
            st = self.status(row)
            ok += st == "ok"
            print(f"{st:<7} {row['doc_id']} {row['file']}")
        print(f"{ok}/{len(self.rows)} ok")
        if remote:
            self.remote_check()
        return 0 if ok == len(self.rows) else 1

    def remote_check(self) -> None:
        """GET every download_url and compare sha256 with the manifest."""
        files, counts = {}, {"ok": 0, "drift": 0, "unreachable": 0}
        tmp = ROOT / "data" / "blobs" / "_remote_tmp.pdf"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        for row in self.rows:
            if not row["download_url"]:
                continue
            if self.download(row["download_url"], tmp):
                st = "ok" if self.sha256_file(tmp) == row["sha256"] else "drift"
            else:
                st = "unreachable"
            tmp.unlink(missing_ok=True)
            files[row["doc_id"]] = st
            counts[st] += 1
            time.sleep(DELAY)
        REMOTE_JSON.write_text(
            json.dumps(
                {
                    "date": dt.date.today().isoformat(),
                    "checked": len(files),
                    "counts": counts,
                    "files": files,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"remote: {counts} of {len(files)} downloadable")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "verify"):
        sp = sub.add_parser(name)
        sp.add_argument("--src", type=Path, help="dataset root containing DE/...")
        if name == "verify":
            sp.add_argument("--remote", action="store_true")
    a = ap.parse_args()
    c = Corpus()
    if a.cmd == "fetch":
        c.fetch(a.src)
        return c.verify(a.src, False)
    return c.verify(a.src, a.remote)


if __name__ == "__main__":
    sys.exit(main())
