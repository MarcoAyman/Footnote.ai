"""The two-level key chain (plan 9.1): a KEK from `.env`, one random DEK per session plus one library DEK.

DEKs are wrapped with the KEK using the cipher layout and AAD ``f"{key_id}|{kind}"`` and stored in the
`Keystore`. Unwrapped DEKs live in a bounded in-process LRU cache; `evict` drops one from the cache (9.3
step 2) and `destroy` also deletes the wrapped key, which crypto-shreds everything encrypted under it (step 3).

Concurrency: one lock covers keystore read + unwrap + cache insert in `dek`, and evict + keystore delete in
`destroy`, so a `dek` racing a `destroy` either finishes first (and destroy then evicts it) or sees the key gone.
Destroyed key ids are tombstoned for the life of the manager: no later `dek` can cache them again, even if a stale
copy of the wrapped key reappears. Only a deliberate new key (`ensure_library_key`) clears a tombstone.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections import OrderedDict
from typing import TYPE_CHECKING

from footnote.crypto.cipher import KEY_BYTES, CryptoError, decrypt, encrypt
from footnote.crypto.keystore import KeyKind, Keystore

if TYPE_CHECKING:
    from footnote.settings import Settings


class KeyManager:
    def __init__(
        self, keystore: Keystore, kek: bytes, cache_size: int = 256, *, library_key_id: str = "library"
    ) -> None:
        if len(kek) != KEY_BYTES:
            raise CryptoError("master key must be 32 bytes")
        self.keystore = keystore
        self._kek = bytes(kek)
        self.cache_size = cache_size
        self.library_key_id = library_key_id
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._destroyed: set[str] = set()  # tombstones: never cached or unwrapped again
        self._lock = threading.RLock()

    def __repr__(self) -> str:  # never the KEK or a DEK
        return f"KeyManager(keystore={str(self.keystore.path)!r}, cached={len(self._cache)})"

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> KeyManager:
        from footnote.settings import get_settings

        s = settings or get_settings()
        return cls(
            Keystore(s.resolve(s.crypto.keystore_path)),
            s.secrets.master_key_bytes(),
            cache_size=s.crypto.dek_cache_size,
            library_key_id=s.crypto.library_key_id,
        )

    # --- wrapping -------------------------------------------------------------------------------

    @staticmethod
    def _wrap_aad(key_id: str, kind: str) -> bytes:
        return f"{key_id}|{kind}".encode()

    def _store_new(self, key_id: str, kind: KeyKind) -> bytes:
        dek = os.urandom(KEY_BYTES)
        with self._lock:
            self.keystore.put(key_id, kind, encrypt(self._kek, dek, self._wrap_aad(key_id, kind)))
            self._destroyed.discard(key_id)  # a deliberately new key under this id
            self._remember(key_id, dek)
        return dek

    def _remember(self, key_id: str, dek: bytes) -> None:
        with self._lock:
            if key_id in self._destroyed:
                return
            self._cache[key_id] = dek
            self._cache.move_to_end(key_id)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)

    # --- public ---------------------------------------------------------------------------------

    def create_session_key(self) -> str:
        """New uuid4 key id with a fresh random DEK, wrapped and stored."""
        key_id = str(uuid.uuid4())
        self._store_new(key_id, "session")
        return key_id

    def ensure_library_key(self) -> str:
        """The library key id; the key is created on first use (safe if two processes race)."""
        with self._lock:
            if self.keystore.get(self.library_key_id) is None:
                try:
                    self._store_new(self.library_key_id, "library")
                except ValueError:  # another process stored it first
                    pass
        return self.library_key_id

    def dek(self, key_id: str) -> bytes:
        """Unwrapped DEK (LRU cached). CryptoError when the key is missing or does not unwrap."""
        with self._lock:  # held across get + unwrap + cache: destroy cannot slip in between
            if key_id in self._destroyed:
                raise CryptoError("unknown or destroyed key id")
            hit = self._cache.get(key_id)
            if hit is not None:
                self._cache.move_to_end(key_id)
                return hit
            found = self.keystore.get(key_id)
            if found is None:
                raise CryptoError("unknown or destroyed key id")
            kind, wrapped = found
            dek = decrypt(self._kek, wrapped, self._wrap_aad(key_id, kind))
            if len(dek) != KEY_BYTES:
                raise CryptoError("unwrapped key has the wrong length")
            self._remember(key_id, dek)
            return dek

    def cached(self, key_id: str) -> bool:
        """Cache probe (tests, 9.3)."""
        with self._lock:
            return key_id in self._cache

    def evict(self, key_id: str) -> None:
        with self._lock:
            self._cache.pop(key_id, None)

    def destroy(self, key_id: str) -> None:
        """Tombstone, evict and delete the wrapped key: data under it can no longer be decrypted."""
        with self._lock:
            self._destroyed.add(key_id)
            self._cache.pop(key_id, None)
            self.keystore.delete(key_id)


# --- process singleton ---------------------------------------------------------------------------

_MANAGER: KeyManager | None = None
_MANAGER_LOCK = threading.Lock()


def get_key_manager() -> KeyManager:
    global _MANAGER
    with _MANAGER_LOCK:
        if _MANAGER is None:
            _MANAGER = KeyManager.from_settings()
        return _MANAGER


def reset_key_manager() -> None:
    global _MANAGER
    with _MANAGER_LOCK:
        if _MANAGER is not None:
            _MANAGER.keystore.close()
        _MANAGER = None
