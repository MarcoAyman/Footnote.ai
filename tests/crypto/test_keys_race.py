"""KeyManager under concurrency: a dek() racing destroy() must never leave the destroyed DEK in the cache (9.3)."""

from __future__ import annotations

import threading

import pytest

from footnote.crypto.cipher import CryptoError
from footnote.crypto.keys import KeyManager
from footnote.crypto.keystore import Keystore

KEK = bytes(range(32))
WAIT = 5.0


@pytest.fixture
def store(tmp_path):
    s = Keystore(tmp_path / "keys.sqlite")
    yield s
    s.close()


class PausingGet:
    """Wraps Keystore.get: the first call for `key_id` returns its row, then waits until released."""

    def __init__(self, store: Keystore, key_id: str) -> None:
        self.real = store.get
        self.key_id = key_id
        self.fetched = threading.Event()
        self.release = threading.Event()
        self.paused = False

    def __call__(self, key_id: str):
        row = self.real(key_id)
        if key_id == self.key_id and not self.paused:
            self.paused = True
            self.fetched.set()
            self.release.wait(WAIT)
        return row


def test_dek_racing_destroy_leaves_no_cached_key(store, monkeypatch):
    km = KeyManager(store, KEK)
    kid = km.create_session_key()
    km.evict(kid)  # force the next dek() to read the keystore
    gate = PausingGet(store, kid)
    monkeypatch.setattr(store, "get", gate)
    errors: list[BaseException] = []

    def reader():
        try:
            km.dek(kid)  # fetched the wrapped key, then paused before unwrap + cache
        except CryptoError:
            pass
        except Exception as exc:  # noqa: BLE001 - surfaced by the assert below
            errors.append(exc)

    t_read = threading.Thread(target=reader)
    t_read.start()
    assert gate.fetched.wait(WAIT)
    t_destroy = threading.Thread(target=km.destroy, args=(kid,))
    t_destroy.start()
    t_destroy.join(0.3)  # with the lock held across get + unwrap + cache, destroy waits here
    gate.release.set()
    t_read.join(WAIT)
    t_destroy.join(WAIT)
    assert not t_read.is_alive() and not t_destroy.is_alive() and not errors
    assert gate.real(kid) is None
    assert not km.cached(kid)
    with pytest.raises(CryptoError):
        km.dek(kid)


def test_destroyed_key_is_tombstoned(store):
    km = KeyManager(store, KEK)
    kid = km.create_session_key()
    _, wrapped = store.get(kid)
    km.destroy(kid)
    store.put(kid, "session", wrapped)  # a stale copy coming back must not revive the key in this process
    with pytest.raises(CryptoError):
        km.dek(kid)
    assert not km.cached(kid)


def test_new_library_key_after_destroy_is_usable(store):
    km = KeyManager(store, KEK)
    lid = km.ensure_library_key()
    old = km.dek(lid)
    km.destroy(lid)
    assert km.ensure_library_key() == lid  # deliberately created again: a different key
    assert km.dek(lid) != old
