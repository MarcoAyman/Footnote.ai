"""Wrapped data keys in a small SQLite file outside Postgres and its dumps (plan 6, 9.1, 9.3).

Opened with ``PRAGMA journal_mode = DELETE`` (no WAL file that could keep a deleted key) and
``PRAGMA secure_delete = ON`` (freed pages are overwritten with zeros). The directory is 0700 and the file
0600. One connection per Keystore, guarded by a lock, so API threadpool workers can share it.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

KeyKind = Literal["session", "library"]
_KINDS = ("session", "library")


class Keystore:
    def __init__(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        if not path.exists():
            # Create the file 0600 before SQLite opens it (the journal inherits the mode).
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        os.chmod(path, 0o600)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode = DELETE")
        self._conn.execute("PRAGMA secure_delete = ON")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS keys ("
            "key_id TEXT PRIMARY KEY, kind TEXT NOT NULL, wrapped BLOB NOT NULL, created_at TEXT NOT NULL)"
        )

    def pragma(self, name: Literal["journal_mode", "secure_delete"]) -> object:
        with self._lock:
            return self._conn.execute(f"PRAGMA {name}").fetchone()[0]

    def put(self, key_id: str, kind: KeyKind, wrapped: bytes) -> None:
        """Store a wrapped key. ValueError if the key id exists or the kind is unknown."""
        if kind not in _KINDS:
            raise ValueError("kind must be session or library")
        created = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO keys (key_id, kind, wrapped, created_at) VALUES (?, ?, ?, ?)",
                    (key_id, kind, bytes(wrapped), created),
                )
            except sqlite3.IntegrityError:
                raise ValueError("key id already exists") from None

    def get(self, key_id: str) -> tuple[str, bytes] | None:
        """(kind, wrapped) or None."""
        with self._lock:
            row = self._conn.execute("SELECT kind, wrapped FROM keys WHERE key_id = ?", (key_id,)).fetchone()
        return (row[0], bytes(row[1])) if row else None

    def delete(self, key_id: str) -> bool:
        """Remove a key (its page is zeroed by secure_delete). True if a row was removed."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM keys WHERE key_id = ?", (key_id,))
            return cur.rowcount > 0

    def key_ids(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute("SELECT key_id FROM keys ORDER BY key_id")]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
