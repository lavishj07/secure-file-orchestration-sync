from __future__ import annotations

import hashlib
import mimetypes
import struct
import uuid
from collections.abc import Iterator
from pathlib import Path

from server.security.crypto import AesGcmStorage, get_cipher

FRAME_PLAINTEXT = 1024 * 1024


def detect_mime(filename: str, sample: bytes | None = None) -> str:
    guessed, _ = mimetypes.guess_type(filename)
    if sample:
        if sample.startswith(b"%PDF"):
            return "application/pdf"
        if sample.startswith(b"\x89PNG"):
            return "image/png"
        if sample[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if sample[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
    return guessed or "application/octet-stream"


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def iter_file(path: Path, chunk_size: int) -> Iterator[bytes]:
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            yield block


class EncryptedBlobStore:
    """Content-addressed encrypted blobs. Filesystem names are random UUIDs."""

    def __init__(self, root: Path, cipher: AesGcmStorage | None = None) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.cipher = cipher or get_cipher()

    def path_for(self, storage_key: str) -> Path:
        # Two-level prefix to keep directories small.
        prefix = storage_key[:2]
        directory = self.root / prefix
        directory.mkdir(parents=True, exist_ok=True)
        return directory / storage_key

    def new_key(self) -> str:
        return uuid.uuid4().hex

    def encrypt_file(self, source: Path, storage_key: str, aad: bytes) -> int:
        dest = self.path_for(storage_key)
        total = 0
        index = 0
        with dest.open("wb") as out, source.open("rb") as inp:
            while True:
                block = inp.read(FRAME_PLAINTEXT)
                if not block:
                    break
                frame_aad = aad + struct.pack(">I", index)
                encrypted = self.cipher.encrypt(block, frame_aad)
                out.write(struct.pack(">I", len(encrypted)))
                out.write(encrypted)
                total += len(encrypted) + 4
                index += 1
        return total

    def decrypt_file(self, storage_key: str, dest: Path, aad: bytes) -> None:
        source = self.path_for(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        index = 0
        with source.open("rb") as inp, dest.open("wb") as out:
            while True:
                header = inp.read(4)
                if not header:
                    break
                if len(header) != 4:
                    raise ValueError("Truncated encrypted blob.")
                (length,) = struct.unpack(">I", header)
                payload = inp.read(length)
                if len(payload) != length:
                    raise ValueError("Truncated encrypted frame.")
                frame_aad = aad + struct.pack(">I", index)
                out.write(self.cipher.decrypt(payload, frame_aad))
                index += 1

    def open_decrypted_bytes(self, storage_key: str, aad: bytes, max_bytes: int) -> bytes:
        source = self.path_for(storage_key)
        chunks: list[bytes] = []
        size = 0
        index = 0
        with source.open("rb") as inp:
            while True:
                header = inp.read(4)
                if not header:
                    break
                (length,) = struct.unpack(">I", header)
                payload = inp.read(length)
                frame_aad = aad + struct.pack(">I", index)
                plain = self.cipher.decrypt(payload, frame_aad)
                size += len(plain)
                if size > max_bytes:
                    raise ValueError("Preview too large.")
                chunks.append(plain)
                index += 1
        return b"".join(chunks)

    def delete(self, storage_key: str) -> None:
        path = self.path_for(storage_key)
        if path.exists():
            path.unlink()

    def exists(self, storage_key: str) -> bool:
        return self.path_for(storage_key).exists()
