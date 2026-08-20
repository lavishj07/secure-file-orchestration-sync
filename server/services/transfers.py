from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.errors import AppError
from server.metrics import ACTIVE_TRANSFERS, snapshot
from server.models import Blob, Transfer, User
from server.repositories import AuditRepository, BlobRepository, TransferRepository
from server.security.rbac import safe_logical_path
from server.services.files import FileService
from server.storage.blobs import EncryptedBlobStore, detect_mime, sha256_file
from shared.constants import AuditEvent, ErrorCode, TransferStatus
from shared.schemas import TransferView, UploadInitResponse
from shared.utils.paths import split_name


def _bitmap_list(bitmap: str, total: int) -> list[int]:
    flags = json.loads(bitmap or "[]")
    return [i for i, present in enumerate(flags) if present]


def _empty_bitmap(total: int) -> str:
    return json.dumps([False] * total)


class TransferService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        store: EncryptedBlobStore,
        files: FileService,
    ) -> None:
        self.session = session
        self.settings = settings
        self.store = store
        self.files = files
        self.transfers = TransferRepository(session)
        self.blobs = BlobRepository(session)
        self.audit = AuditRepository(session)

    def staging_dir(self, transfer_id: str) -> Path:
        path = self.settings.staging_dir / transfer_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _view(self, item: Transfer) -> TransferView:
        return TransferView(
            id=item.id,
            direction=item.direction,
            status=item.status,
            filename=item.filename,
            logical_path=item.logical_path,
            bytes_total=item.bytes_total,
            bytes_done=item.bytes_done,
            total_chunks=item.total_chunks,
            received_chunks=_bitmap_list(item.received_bitmap, item.total_chunks),
            error=item.error,
        )

    async def init_upload(
        self,
        user: User,
        path: str,
        size: int,
        chunk_size: int,
        content_hash: str | None,
        mime_type: str | None,
    ) -> UploadInitResponse:
        path = safe_logical_path(path, self.settings.max_path_depth)
        cfg_max = self.settings.max_file_size
        if size > cfg_max:
            raise AppError(ErrorCode.FILE_TOO_LARGE, "File exceeds the configured size limit.", 400)
        if user.storage_used + size > self.settings.max_storage_per_user:
            raise AppError(ErrorCode.QUOTA_EXCEEDED, "Storage quota exceeded.", 400)
        active = await self.transfers.active_count(user.id)
        if active >= self.settings.max_concurrent_transfers:
            raise AppError(ErrorCode.RATE_LIMITED, "Too many concurrent transfers.", 429)
        chunk_size = min(max(chunk_size, 64 * 1024), self.settings.chunk_size)
        total = max(1, math.ceil(size / chunk_size)) if size else 1

        existing_file = await self.files.files.get_by_path(user.id, path)
        if content_hash:
            blob = await self.blobs.get_by_hash(content_hash)
            if blob:
                blob.ref_count += 1
                file_rec = await self.files.attach_blob(
                    user, path, blob, size, content_hash, mime_type, split_name(path)[1]
                )
                await self.audit.add(AuditEvent.FILE_UPLOAD, "deduplicated", user.id, path)
                snapshot.record_upload(size, 0.01)
                return UploadInitResponse(
                    transfer_id="dedup",
                    chunk_size=chunk_size,
                    total_chunks=0,
                    received_chunks=[],
                    existing_file_id=file_rec.id,
                    deduplicated=True,
                )

        item = Transfer(
            user_id=user.id,
            file_id=existing_file.id if existing_file else None,
            direction="upload",
            status=TransferStatus.PENDING,
            filename=split_name(path)[1],
            logical_path=path,
            mime_type=mime_type,
            bytes_total=size,
            bytes_done=0,
            chunk_size=chunk_size,
            total_chunks=total,
            received_bitmap=_empty_bitmap(total),
            expected_hash=content_hash,
        )
        await self.transfers.add(item)
        self.staging_dir(item.id)
        ACTIVE_TRANSFERS.inc()
        return UploadInitResponse(
            transfer_id=item.id,
            chunk_size=chunk_size,
            total_chunks=total,
            received_chunks=[],
            existing_file_id=existing_file.id if existing_file else None,
            deduplicated=False,
        )

    async def resume(self, user: User, transfer_id: str) -> UploadInitResponse:
        item = await self._owned(user, transfer_id)
        return UploadInitResponse(
            transfer_id=item.id,
            chunk_size=item.chunk_size,
            total_chunks=item.total_chunks,
            received_chunks=_bitmap_list(item.received_bitmap, item.total_chunks),
            existing_file_id=item.file_id,
            deduplicated=False,
        )

    async def put_chunk(
        self, user: User, transfer_id: str, index: int, data: bytes, checksum: str | None
    ) -> TransferView:
        item = await self._owned(user, transfer_id)
        if item.status in {TransferStatus.CANCELLED, TransferStatus.COMPLETED}:
            raise AppError(ErrorCode.CONFLICT, "Transfer is no longer writable.", 409)
        if index < 0 or index >= item.total_chunks:
            raise AppError(ErrorCode.CHUNK_INVALID, "Chunk index is out of range.", 400)
        if len(data) > item.chunk_size:
            raise AppError(ErrorCode.CHUNK_INVALID, "Chunk exceeds configured size.", 400)
        if checksum:
            import hashlib

            actual = hashlib.sha256(data).hexdigest()
            if actual != checksum:
                await self.audit.add(
                    AuditEvent.INTEGRITY_FAILURE,
                    "chunk",
                    user.id,
                    item.logical_path,
                    metadata={"index": index},
                )
                raise AppError(ErrorCode.INTEGRITY_FAILURE, "Chunk checksum mismatch.", 400)
        flags = json.loads(item.received_bitmap or "[]")
        dest = self.staging_dir(item.id) / f"{index}.chunk"
        dest.write_bytes(data)
        if not flags[index]:
            flags[index] = True
            item.bytes_done += len(data)
        item.received_bitmap = json.dumps(flags)
        item.status = TransferStatus.IN_PROGRESS
        item.updated_at = datetime.utcnow()
        return self._view(item)

    async def complete_upload(self, user: User, transfer_id: str, ip: str | None) -> TransferView:
        item = await self._owned(user, transfer_id)
        flags = json.loads(item.received_bitmap or "[]")
        if not all(flags):
            missing = [i for i, ok in enumerate(flags) if not ok]
            raise AppError(
                ErrorCode.CHUNK_INVALID,
                f"Missing chunks: {missing[:12]}",
                400,
            )
        assembled = self.staging_dir(item.id) / "assembled"
        with assembled.open("wb") as out:
            for i in range(item.total_chunks):
                part = self.staging_dir(item.id) / f"{i}.chunk"
                out.write(part.read_bytes())
        digest = await asyncio.to_thread(sha256_file, assembled)
        if item.expected_hash and item.expected_hash != digest:
            item.status = TransferStatus.FAILED
            item.error = "integrity"
            snapshot.record_failure()
            await self.audit.add(AuditEvent.INTEGRITY_FAILURE, "file", user.id, item.logical_path)
            raise AppError(ErrorCode.INTEGRITY_FAILURE, "Assembled file hash does not match.", 400)
        if assembled.stat().st_size != item.bytes_total:
            item.status = TransferStatus.FAILED
            snapshot.record_failure()
            raise AppError(ErrorCode.INTEGRITY_FAILURE, "Assembled size does not match.", 400)

        blob = await self.blobs.get_by_hash(digest)
        if blob is None:
            key = self.store.new_key()
            aad = digest.encode()
            encrypted_size = await asyncio.to_thread(self.store.encrypt_file, assembled, key, aad)
            blob = Blob(
                content_hash=digest,
                size=item.bytes_total,
                encrypted_size=encrypted_size,
                ref_count=1,
                storage_key=key,
            )
            await self.blobs.add(blob)
        else:
            blob.ref_count += 1

        mime = item.mime_type or detect_mime(item.filename, assembled.read_bytes()[:16])
        file_rec = await self.files.attach_blob(
            user, item.logical_path, blob, item.bytes_total, digest, mime, item.filename
        )
        item.file_id = file_rec.id
        item.status = TransferStatus.COMPLETED
        item.updated_at = datetime.utcnow()
        await self.audit.add(AuditEvent.FILE_UPLOAD, "ok", user.id, item.logical_path, ip)
        snapshot.record_upload(item.bytes_total, 0.2)
        self._cleanup_staging(item.id)
        return self._view(item)

    async def cancel(self, user: User, transfer_id: str) -> TransferView:
        item = await self._owned(user, transfer_id)
        item.status = TransferStatus.CANCELLED
        item.updated_at = datetime.utcnow()
        self._cleanup_staging(item.id)
        return self._view(item)

    async def init_download(self, user: User, file_id: str, version: int | None) -> TransferView:
        rec = await self.files.ensure_owned(user, file_id)
        if rec.is_dir or not rec.blob_id:
            raise AppError(ErrorCode.FILE_NOT_FOUND, "File has no downloadable content.", 404)
        blob_id = rec.blob_id
        size = rec.size
        digest = rec.content_hash
        if version is not None:
            row = await self.files.versions.get(rec.id, version)
            if row is None:
                raise AppError(ErrorCode.NOT_FOUND, "Version does not exist.", 404)
            blob_id = row.blob_id
            size = row.size
            digest = row.content_hash
        blob = await self.blobs.get(blob_id)
        if blob is None:
            raise AppError(ErrorCode.FILE_NOT_FOUND, "Blob is missing.", 404)
        chunk_size = self.settings.chunk_size
        total = max(1, math.ceil(size / chunk_size))
        item = Transfer(
            user_id=user.id,
            file_id=rec.id,
            direction="download",
            status=TransferStatus.IN_PROGRESS,
            filename=rec.name,
            logical_path=rec.logical_path,
            mime_type=rec.mime_type,
            bytes_total=size,
            bytes_done=0,
            chunk_size=chunk_size,
            total_chunks=total,
            received_bitmap=_empty_bitmap(total),
            expected_hash=digest,
        )
        await self.transfers.add(item)
        plain = self.staging_dir(item.id) / "plain"
        await asyncio.to_thread(self.store.decrypt_file, blob.storage_key, plain, (digest or "").encode())
        actual = await asyncio.to_thread(sha256_file, plain)
        if digest and actual != digest:
            item.status = TransferStatus.FAILED
            snapshot.record_failure()
            await self.audit.add(AuditEvent.INTEGRITY_FAILURE, "download", user.id, rec.logical_path)
            raise AppError(ErrorCode.INTEGRITY_FAILURE, "Stored file failed integrity verification.", 409)
        return self._view(item)

    async def download_chunk(self, user: User, transfer_id: str, index: int) -> bytes:
        item = await self._owned(user, transfer_id)
        if item.direction != "download":
            raise AppError(ErrorCode.TRANSFER_NOT_FOUND, "Not a download transfer.", 404)
        if index < 0 or index >= item.total_chunks:
            raise AppError(ErrorCode.CHUNK_INVALID, "Chunk index is out of range.", 400)
        plain = self.staging_dir(item.id) / "plain"
        offset = index * item.chunk_size
        with plain.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(item.chunk_size)
        flags = json.loads(item.received_bitmap or "[]")
        if not flags[index]:
            flags[index] = True
            item.bytes_done += len(data)
            item.received_bitmap = json.dumps(flags)
        if all(json.loads(item.received_bitmap)):
            item.status = TransferStatus.COMPLETED
            snapshot.record_download(item.bytes_total, 0.2)
            await self.audit.add(AuditEvent.FILE_DOWNLOAD, "ok", user.id, item.logical_path)
        return data

    async def get(self, user: User, transfer_id: str) -> TransferView:
        return self._view(await self._owned(user, transfer_id))

    async def history(self, user: User) -> list[TransferView]:
        rows = await self.transfers.list_for_user(user.id)
        return [self._view(row) for row in rows]

    async def _owned(self, user: User, transfer_id: str) -> Transfer:
        item = await self.transfers.get(transfer_id)
        if item is None or item.user_id != user.id:
            raise AppError(ErrorCode.TRANSFER_NOT_FOUND, "Transfer does not exist.", 404)
        return item

    def _cleanup_staging(self, transfer_id: str) -> None:
        path = self.settings.staging_dir / transfer_id
        if path.exists():
            for child in path.iterdir():
                child.unlink(missing_ok=True)
            path.rmdir()
