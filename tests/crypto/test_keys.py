"""crypto/keys.py: per-session DEKs and the library key, wrapped under the KEK with AAD `key_id|kind` (9.1)."""

import os
import uuid

import pytest

from footnote.crypto import keys as keys_mod
from footnote.crypto.cipher import CryptoError, decrypt
from footnote.crypto.keys import KeyManager, get_key_manager, reset_key_manager
from footnote.crypto.keystore import Keystore

KEK = bytes(range(32))


@pytest.fixture
def store(tmp_path):
    s = Keystore(tmp_path / "keys.sqlite")
    yield s
    s.close()


def test_session_key_is_wrapped_with_key_id_and_kind(store):
    km = KeyManager(store, KEK)
    kid = km.create_session_key()
    assert uuid.UUID(kid).version == 4
    dek = km.dek(kid)
    assert len(dek) == 32
    kind, wrapped = store.get(kid)
    assert kind == "session" and dek not in wrapped
    assert decrypt(KEK, wrapped, f"{kid}|session".encode()) == dek
    with pytest.raises(CryptoError):
        decrypt(KEK, wrapped, f"{kid}|library".encode())


def test_dek_survives_a_new_manager(store):
    kid = KeyManager(store, KEK).create_session_key()
    a = KeyManager(store, KEK).dek(kid)
    b = KeyManager(store, KEK).dek(kid)
    assert a == b


def test_each_session_gets_its_own_key(store):
    km = KeyManager(store, KEK)
    assert km.dek(km.create_session_key()) != km.dek(km.create_session_key())


def test_wrong_kek_fails(store):
    kid = KeyManager(store, KEK).create_session_key()
    with pytest.raises(CryptoError):
        KeyManager(store, os.urandom(32)).dek(kid)


def test_wrapped_key_moved_to_another_id_fails(store):
    km = KeyManager(store, KEK)
    a = km.create_session_key()
    _, wrapped = store.get(a)
    store.put("moved", "session", wrapped)
    with pytest.raises(CryptoError):
        KeyManager(store, KEK).dek("moved")


def test_unknown_key_raises(store):
    with pytest.raises(CryptoError):
        KeyManager(store, KEK).dek("missing")


def test_destroy_removes_key_and_cache(store):
    km = KeyManager(store, KEK)
    kid = km.create_session_key()
    km.dek(kid)
    assert km.cached(kid)
    km.destroy(kid)
    assert not km.cached(kid)
    assert store.get(kid) is None
    with pytest.raises(CryptoError):
        km.dek(kid)
    km.destroy(kid)  # idempotent


def test_evict_drops_cache_only(store):
    km = KeyManager(store, KEK)
    kid = km.create_session_key()
    dek = km.dek(kid)
    km.evict(kid)
    assert not km.cached(kid)
    assert km.dek(kid) == dek


def test_lru_cache_is_bounded(store):
    km = KeyManager(store, KEK, cache_size=2)
    a, b, c = (km.create_session_key() for _ in range(3))
    for k in (a, b, c):
        km.dek(k)
    assert not km.cached(a) and km.cached(b) and km.cached(c)
    km.dek(b)
    km.dek(a)
    assert km.cached(a) and km.cached(b) and not km.cached(c)


def test_library_key_created_once(store):
    km = KeyManager(store, KEK)
    lid = km.ensure_library_key()
    assert lid == "library"
    dek = km.dek(lid)
    assert km.ensure_library_key() == "library"
    assert KeyManager(store, KEK).ensure_library_key() == "library"
    assert KeyManager(store, KEK).dek("library") == dek
    assert store.get("library")[0] == "library"


def test_bad_kek_length(store):
    with pytest.raises(CryptoError):
        KeyManager(store, b"short")


def test_from_settings_and_singleton(make_settings, tmp_path):
    path = tmp_path / "ks" / "keys.sqlite"
    make_settings({"crypto": {"keystore_path": str(path), "dek_cache_size": 7, "library_key_id": "lib"}})
    reset_key_manager()
    try:
        km = get_key_manager()
        assert km is get_key_manager()
        assert km.cache_size == 7
        assert km.ensure_library_key() == "lib"
        assert path.is_file()
    finally:
        reset_key_manager()
    assert keys_mod._MANAGER is None
