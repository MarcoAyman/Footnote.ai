"""App-level AES-256-GCM for every encrypted column and upload blob (plan 6, 9.1; brief S3).

Ciphertext layout: ``version(1) | nonce(12) | ciphertext + tag(16)``. The AAD binds a value to its place:
for each part of ``(table, column, *pk)`` a 4-byte big-endian length followed by the UTF-8 bytes, with pk
parts as ``str(value)`` (uuid: lowercase hyphenated, int: decimal). A value copied to another row, column or
table therefore fails authentication.

``CryptoError`` messages are fixed strings: never a key, a plaintext or a ciphertext.
"""

from __future__ import annotations

import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION: int = 1  # settings.crypto.version_byte (a test keeps them equal)
NONCE_BYTES = 12  # settings.crypto.nonce_bytes
KEY_BYTES = 32  # settings.crypto.dek_bytes
TAG_BYTES = 16
_MIN_BLOB = 1 + NONCE_BYTES + TAG_BYTES


class CryptoError(Exception):
    """Encryption or decryption failed. The message never contains key material or plaintext."""


def aad(table: str, column: str, pk: tuple[object, ...]) -> bytes:
    """Length-prefixed ``(table, column, *pk)``: 4-byte big-endian length + UTF-8 bytes per part."""
    if not pk:
        raise ValueError("aad needs at least one primary-key part")
    out = bytearray()
    for part in (table, column, *(str(v) for v in pk)):
        raw = part.encode("utf-8")
        out += len(raw).to_bytes(4, "big") + raw
    return bytes(out)


def _aead(key: bytes) -> AESGCM:
    if not isinstance(key, bytes | bytearray) or len(key) != KEY_BYTES:
        raise CryptoError("key must be 32 bytes")
    return AESGCM(bytes(key))


def encrypt(dek: bytes, plaintext: bytes, aad: bytes) -> bytes:
    """AES-256-GCM under ``dek`` with a fresh random 96-bit nonce."""
    nonce = os.urandom(NONCE_BYTES)
    return bytes([VERSION]) + nonce + _aead(dek).encrypt(nonce, bytes(plaintext), aad)


def decrypt(dek: bytes, blob: bytes, aad: bytes) -> bytes:
    """Inverse of `encrypt`. CryptoError on a short blob, an unknown version byte or a failed tag."""
    blob = bytes(blob)
    if len(blob) < _MIN_BLOB:
        raise CryptoError("ciphertext too short")
    if blob[0] != VERSION:
        raise CryptoError("unsupported ciphertext version")
    aead = _aead(dek)
    try:
        return aead.decrypt(blob[1 : 1 + NONCE_BYTES], blob[1 + NONCE_BYTES :], aad)
    except InvalidTag:
        raise CryptoError("authentication failed (wrong key, moved or tampered value)") from None


def encrypt_text(dek: bytes, text: str, aad: bytes) -> bytes:
    return encrypt(dek, text.encode("utf-8"), aad)


def decrypt_text(dek: bytes, blob: bytes, aad: bytes) -> str:
    raw = decrypt(dek, blob, aad)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CryptoError("decrypted value is not UTF-8") from None


def hmac_key(dek: bytes) -> bytes:
    """HKDF-SHA256(ikm=dek, salt=None, info=settings.crypto.hmac_info), 32 bytes."""
    from footnote.settings import get_settings

    if len(dek) != KEY_BYTES:
        raise CryptoError("key must be 32 bytes")
    info = get_settings().crypto.hmac_info.encode("utf-8")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(bytes(dek))


def hmac_hex(dek: bytes, data: bytes) -> str:
    """HMAC-SHA256 of ``data`` under ``hmac_key(dek)``, lowercase hex (file_hmac, case_no_hmac, fingerprints)."""
    return hmac.new(hmac_key(dek), bytes(data), hashlib.sha256).hexdigest()
