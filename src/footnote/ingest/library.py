"""The library corpus as ingestion sees it (I0 fetch + verify): manifest rows, profile families, sha256 checks."""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from footnote.ingest.model import DocSource, Family, FetchState, UnsearchableReason
from footnote.settings import Settings
from footnote.types import library_document_id

_FAMILY_RE = re.compile(r"^F\d{1,2}$")
_KEY_RE = re.compile(r"\b[A-C]\d{2}\b")


@dataclass(frozen=True)
class LibraryDoc:
    source: DocSource
    path: Path  # absolute path under paths.corpus_dir


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def load_families(settings: Settings) -> dict[str, Family]:
    """doc key ("A01") -> family, from the family table in data/profile/PROFILE.md (section 1).

    The table is keyed by doc key, so it also covers rows whose file name the profile redacts (B28).
    """
    out: dict[str, Family] = {}
    for line in settings.resolve(settings.paths.profile_path).read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and _FAMILY_RE.match(cells[0]):
            for key in _KEY_RE.findall(cells[-1]):
                out[key] = Family(cells[0])
    return out


def _unsearchable(row: dict[str, str]) -> UnsearchableReason | None:
    if row.get("searchable", "yes") == "yes":
        return None
    return (
        UnsearchableReason.PII
        if "personal" in row.get("unsearchable_reason", "")
        else UnsearchableReason.HANDWRITING
    )


def library_docs(settings: Settings, *, index: str = "all", only: set[str] | None = None) -> list[LibraryDoc]:
    """Manifest rows in manifest order, verified against their sha256 (ok | drift | missing).

    index="slice" keeps redistributable == yes only (12.3). `only` filters by manifest doc_id or file name.
    A drifted file is ingested under the id of the bytes actually read and marked `drift`.
    """
    families = load_families(settings)
    root = settings.resolve(settings.paths.corpus_dir)
    docs: list[LibraryDoc] = []
    for row in _read_csv(settings.resolve(settings.paths.manifest_path)):
        if index == "slice" and row["redistributable"] != "yes":
            continue
        if only and row["doc_id"] not in only and row["file"] not in only:
            continue
        path = root / row["path"]
        if path.is_file():
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            state = FetchState.OK if sha == row["sha256"] else FetchState.DRIFT
            size = len(data)
        else:
            sha, state, size = row["sha256"], FetchState.MISSING, 0
        reason = _unsearchable(row)
        docs.append(
            LibraryDoc(
                source=DocSource(
                    document_id=str(library_document_id(sha)),
                    scope="library",
                    name=row["file"],
                    sha256=sha,
                    bytes=size,
                    doc_key=row["doc_id"],
                    rel_path=row["path"],
                    title=row.get("title") or None,
                    family=families.get(row["doc_id"]),
                    language=row.get("lang") or "de",
                    searchable=reason is None,
                    unsearchable_reason=reason,
                    redistributable=row.get("redistributable") or None,
                    fetch=state,
                ),
                path=path,
            )
        )
    return docs
