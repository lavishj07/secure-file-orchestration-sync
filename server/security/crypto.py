from __future__ import annotations

import base64
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from server.config import Settings, get_settings


class EncryptionError(RuntimeError):
    pass


def load_key(settings: Settings | None = None) -> bytes:
    settings = settings or get_settings()
    if not settings.encryption_key:
        raise EncryptionError(
            "ENCRYPTION_KEY is not set. Generate a 32-byte base64 key before starting the server."
        )
    try:
        key = base64.b64decode(settings.encryption_key)
    except Exception as exc:
        raise EncryptionError("ENCRYPTION_KEY is not valid base64.") from exc
    if len(key) != 32:
        raise EncryptionError("ENCRYPTION_KEY must decode to 32 bytes for AES-256-GCM.")
    return key


class AesGcmStorage:
    """Authenticated encryption for blobs at rest. Nonce is prepended to ciphertext."""

    def __init__(self, key: bytes) -> None:
        self._aes = AESGCM(key)

    def encrypt(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        nonce = AESGCM.generate_key(bit_length=96)[:12]
        # AESGCM.generate_key is for keys; use os.urandom via cryptography recommended path
        from os import urandom

        nonce = urandom(12)
        return nonce + self._aes.encrypt(nonce, plaintext, aad)

    def decrypt(self, payload: bytes, aad: bytes = b"") -> bytes:
        if len(payload) < 13:
            raise EncryptionError("Ciphertext is truncated.")
        nonce, ciphertext = payload[:12], payload[12:]
        return self._aes.decrypt(nonce, ciphertext, aad)


@lru_cache
def get_cipher() -> AesGcmStorage:
    return AesGcmStorage(load_key())
