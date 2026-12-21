"""Encrypted upload blobs: ``<blobs_dir>/<doc_id>.pdf.enc`` = encrypt(dek, pdf, aad("blobs", "pdf", (doc_id,))).

Helper module of P1a (plan 9.1). Written atomically (tmp + rename) with mode 0600; session delete removes them.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from footnote.crypto.cipher import aad, decrypt, encrypt


def blobs_dir() -> Path:
    from footnote.settings import get_settings

    s = get_settings()
    return s.resolve(s.paths.blobs_dir)


def blob_path(doc_id: uuid.UUID, directory: Path | None = None) -> Path:
    return (directory or blobs_dir()) / f"{uuid.UUID(str(doc_id))}.pdf.enc"


def blob_aad(doc_id: uuid.UUID) -> bytes:
    return aad("blobs", "pdf", (uuid.UUID(str(doc_id)),))


def write_blob(dek: bytes, doc_id: uuid.UUID, pdf_bytes: bytes, *, directory: Path | None = None) -> Path:
    path = blob_path(doc_id, directory)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(encrypt(dek, pdf_bytes, blob_aad(doc_id)))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def read_blob(dek: bytes, doc_id: uuid.UUID, *, directory: Path | None = None) -> bytes:
    return decrypt(dek, blob_path(doc_id, directory).read_bytes(), blob_aad(doc_id))


def remove_blob(doc_id: uuid.UUID, *, directory: Path | None = None) -> bool:
    """Delete the blob (and a stray tmp file). True if the blob existed."""
    path = blob_path(doc_id, directory)
    path.with_name(path.name + ".tmp").unlink(missing_ok=True)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True
