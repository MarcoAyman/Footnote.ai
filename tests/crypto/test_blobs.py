"""crypto/blobs.py: encrypted upload files bound to their document id."""

import os
import stat
import uuid

import pytest

from footnote.crypto.blobs import blob_path, read_blob, remove_blob, write_blob
from footnote.crypto.cipher import CryptoError

DEK = bytes(range(32))
PDF = b"%PDF-1.7 kanarienvogel blob canary"


def test_round_trip_private_and_removed(tmp_path):
    did = uuid.uuid4()
    p = write_blob(DEK, did, PDF, directory=tmp_path)
    assert p == tmp_path / f"{did}.pdf.enc"
    assert stat.S_IMODE(os.stat(p).st_mode) & 0o077 == 0
    assert b"kanarienvogel" not in p.read_bytes()
    assert read_blob(DEK, did, directory=tmp_path) == PDF
    assert remove_blob(did, directory=tmp_path) is True
    assert not p.exists()
    assert remove_blob(did, directory=tmp_path) is False


def test_blob_renamed_to_another_document_fails(tmp_path):
    a, b = uuid.uuid4(), uuid.uuid4()
    write_blob(DEK, a, PDF, directory=tmp_path)
    blob_path(a, tmp_path).rename(blob_path(b, tmp_path))
    with pytest.raises(CryptoError):
        read_blob(DEK, b, directory=tmp_path)


def test_default_dir_from_settings(make_settings, tmp_path):
    make_settings({"paths": {"blobs_dir": str(tmp_path / "blobs")}})
    did = uuid.uuid4()
    assert blob_path(did) == tmp_path / "blobs" / f"{did}.pdf.enc"
