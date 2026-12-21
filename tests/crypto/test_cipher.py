"""crypto/cipher.py: AES-256-GCM values with a version byte and a (table, column, pk) AAD (plan 6, 9.1; brief S3)."""

import os
import uuid

import pytest

from footnote.crypto import cipher
from footnote.crypto.cipher import CryptoError, aad, decrypt, decrypt_text, encrypt, encrypt_text, hmac_hex

DEK = bytes(range(32))
CANARY = "kanarienvogel-7f3a nur im Klartext"


def test_version_matches_settings(settings):
    assert cipher.VERSION == settings.crypto.version_byte == 1


def test_aad_layout_is_length_prefixed():
    sid = uuid.UUID("12345678-1234-5678-1234-567812345678")
    got = aad("pages", "text_enc", (sid, 3))
    parts = [b"pages", b"text_enc", str(sid).encode(), b"3"]
    assert got == b"".join(len(p).to_bytes(4, "big") + p for p in parts)


def test_aad_is_unambiguous():
    # Plain concatenation would make these equal; length prefixes keep them apart.
    assert aad("ab", "c", (1,)) != aad("a", "bc", (1,))
    assert aad("t", "c", (12, 3)) != aad("t", "c", (1, 23))


def test_aad_rejects_empty_pk():
    with pytest.raises(ValueError):
        aad("sessions", "title_enc", ())


def test_round_trip_and_layout():
    a = aad("sessions", "title_enc", (uuid.uuid4(),))
    blob = encrypt(DEK, CANARY.encode(), a)
    assert blob[0] == cipher.VERSION
    assert len(blob) == 1 + 12 + len(CANARY.encode()) + 16
    assert decrypt(DEK, blob, a) == CANARY.encode()
    assert decrypt_text(DEK, encrypt_text(DEK, CANARY, a), a) == CANARY


def test_fresh_nonce_each_time():
    a = aad("t", "c", (1,))
    assert encrypt(DEK, b"same", a) != encrypt(DEK, b"same", a)


def test_tamper_any_byte_fails():
    a = aad("turns", "answer_enc", (uuid.uuid4(),))
    blob = encrypt(DEK, b"answer text", a)
    for i in range(len(blob)):
        bad = bytearray(blob)
        bad[i] ^= 0x01
        with pytest.raises(CryptoError):
            decrypt(DEK, bytes(bad), a)


def test_moved_to_another_row_fails():
    a_row = aad("sessions", "title_enc", (uuid.uuid4(),))
    b_row = aad("sessions", "title_enc", (uuid.uuid4(),))
    blob = encrypt(DEK, b"title", a_row)
    with pytest.raises(CryptoError):
        decrypt(DEK, blob, b_row)


def test_moved_to_another_column_or_table_fails():
    did = uuid.uuid4()
    blob = encrypt(DEK, b"name", aad("documents", "name_enc", (did,)))
    with pytest.raises(CryptoError):
        decrypt(DEK, blob, aad("documents", "title_enc", (did,)))
    with pytest.raises(CryptoError):
        decrypt(DEK, blob, aad("sessions", "name_enc", (did,)))


def test_composite_pk_order_matters():
    did = uuid.uuid4()
    blob = encrypt(DEK, b"chunk", aad("chunks", "text_enc", (did, 4)))
    with pytest.raises(CryptoError):
        decrypt(DEK, blob, aad("chunks", "text_enc", (did, 5)))


def test_wrong_version_byte_fails():
    a = aad("t", "c", (1,))
    blob = bytearray(encrypt(DEK, b"x", a))
    blob[0] = 2
    with pytest.raises(CryptoError, match="version"):
        decrypt(DEK, bytes(blob), a)


def test_wrong_dek_fails():
    a = aad("t", "c", (1,))
    blob = encrypt(DEK, b"x", a)
    with pytest.raises(CryptoError):
        decrypt(os.urandom(32), blob, a)


@pytest.mark.parametrize("blob", [b"", b"\x01", b"\x01" + b"\x00" * 27])
def test_short_blob_fails(blob):
    with pytest.raises(CryptoError):
        decrypt(DEK, blob, aad("t", "c", (1,)))


def test_bad_key_length_fails():
    with pytest.raises(CryptoError):
        encrypt(b"short", b"x", aad("t", "c", (1,)))


def test_errors_never_carry_key_or_plaintext():
    a = aad("t", "c", (1,))
    blob = encrypt(DEK, CANARY.encode(), a)
    for call in (
        lambda: decrypt(os.urandom(32), blob, a),
        lambda: decrypt(DEK, blob[:-1] + bytes([blob[-1] ^ 1]), a),
        lambda: decrypt(DEK, b"\x09" + blob[1:], a),
    ):
        with pytest.raises(CryptoError) as ei:
            call()
        text = str(ei.value) + repr(ei.value)
        assert CANARY not in text and DEK.hex() not in text and repr(DEK) not in text


def test_hmac_is_deterministic_and_key_separated(settings):
    other = os.urandom(32)
    h = hmac_hex(DEK, b"file bytes")
    assert h == hmac_hex(DEK, b"file bytes")
    assert len(h) == 64 and h == h.lower()
    assert h != hmac_hex(other, b"file bytes")
    assert h != hmac_hex(DEK, b"file bytez")
    # The HMAC key is derived (HKDF), not the DEK itself.
    import hashlib
    import hmac as std_hmac

    assert h != std_hmac.new(DEK, b"file bytes", hashlib.sha256).hexdigest()
    assert cipher.hmac_key(DEK) != DEK and len(cipher.hmac_key(DEK)) == 32


def test_hmac_info_comes_from_settings(make_settings):
    a = hmac_hex(DEK, b"x")
    make_settings({"crypto": {"hmac_info": "footnote/hmac/other"}})
    assert hmac_hex(DEK, b"x") != a
