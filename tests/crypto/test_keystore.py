"""crypto/keystore.py: wrapped DEKs in SQLite, journal_mode DELETE, secure_delete ON, never a WAL (plan 6, 9.3)."""

import os
import sqlite3
import stat

import pytest

from footnote.crypto.keystore import Keystore


@pytest.fixture
def ks(tmp_path):
    k = Keystore(tmp_path / "sub" / "keys.sqlite")
    yield k
    k.close()


def test_creates_dir_and_table(tmp_path, ks):
    path = tmp_path / "sub" / "keys.sqlite"
    assert path.is_file()
    cols = [r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(keys)")]
    assert cols == ["key_id", "kind", "wrapped", "created_at"]


def test_pragmas(ks):
    assert ks.pragma("journal_mode") == "delete"
    assert ks.pragma("secure_delete") == 1


def test_file_is_private(tmp_path, ks):
    mode = stat.S_IMODE(os.stat(tmp_path / "sub" / "keys.sqlite").st_mode)
    assert mode & 0o077 == 0
    assert stat.S_IMODE(os.stat(tmp_path / "sub").st_mode) & 0o077 == 0


def test_put_get_delete(ks):
    ks.put("k1", "session", b"\x01wrapped-bytes")
    assert ks.get("k1") == ("session", b"\x01wrapped-bytes")
    assert ks.get("nope") is None
    assert ks.key_ids() == ["k1"]
    assert ks.delete("k1") is True
    assert ks.get("k1") is None
    assert ks.delete("k1") is False


def test_put_rejects_duplicate_and_bad_kind(ks):
    ks.put("k1", "library", b"w")
    with pytest.raises(ValueError):
        ks.put("k1", "library", b"other")
    assert ks.get("k1") == ("library", b"w")
    with pytest.raises(ValueError):
        ks.put("k2", "other", b"w")  # type: ignore[arg-type]


def test_no_wal_file_ever(tmp_path, ks):
    for i in range(20):
        ks.put(f"k{i}", "session", os.urandom(60))
    for i in range(0, 20, 2):
        ks.delete(f"k{i}")
    names = os.listdir(tmp_path / "sub")
    assert names == ["keys.sqlite"]  # no -wal, -shm or leftover journal


def test_secure_delete_zeroes_the_wrapped_bytes(tmp_path, ks):
    marker = b"WRAPPED-KEY-MARKER-" + os.urandom(16).hex().encode()
    ks.put("victim", "session", marker)
    ks.put("keeper", "session", b"keeper-bytes")
    path = tmp_path / "sub" / "keys.sqlite"
    assert marker in path.read_bytes()
    ks.delete("victim")
    data = path.read_bytes()
    assert marker not in data
    assert b"victim" not in data
    assert ks.get("keeper") == ("session", b"keeper-bytes")


def test_reopen_keeps_keys(tmp_path):
    p = tmp_path / "keys.sqlite"
    a = Keystore(p)
    a.put("k", "session", b"w")
    a.close()
    b = Keystore(p)
    assert b.get("k") == ("session", b"w")
    b.close()
