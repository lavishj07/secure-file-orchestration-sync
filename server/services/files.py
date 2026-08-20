from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.errors import AppError
from server.models import Blob, FileRecord, FileVersion, User
from server.repositories import (
    AuditRepository,
    BlobRepository,
    FileRepository,
    VersionRepository,
)
from server.security.rbac import safe_logical_path, safe_name
from server.storage.blobs import EncryptedBlobStore, detect_mime
from server.websocket.hub import hub
from shared.constants import AuditEvent, ErrorCode, EventType
from shared.schemas import FileNode, FileVersionView, WSEvent
from shared.utils.paths import join_logical, parent_logical_path, split_name


class FileService:
    def __init__(self, session: AsyncSession, settings: Settings, store: EncryptedBlobStore) -> None:
        self.session = session
        self.settings = settings
        self.store = store
        self.files = FileRepository(session)
        self.blobs = BlobRepository(session)
        self.versions = VersionRepository(session)
        self.audit = AuditRepository(session)

    def _node(self, item: FileRecord) -> FileNode:
        return FileNode.model_validate(item)

    async def ensure_owned(self, user: User, file_id: str) -> FileRecord:
        item = await self.files.get(file_id)
        if item is None or item.owner_id != user.id:
            raise AppError(ErrorCode.FILE_NOT_FOUND, "Requested file does not exist.", 404)
        return item

    async def get_by_path(self, user: User, path: str) -> FileRecord:
        path = safe_logical_path(path, self.settings.max_path_depth)
        if path == "/":
            raise AppError(ErrorCode.FILE_NOT_FOUND, "Root is not a file record.", 404)
        item = await self.files.get_by_path(user.id, path)
        if item is None:
            raise AppError(ErrorCode.FILE_NOT_FOUND, "Requested file does not exist.", 404)
        return item

    async def mkdir(self, user: User, path: str, ip: str | None) -> FileRecord:
        path = safe_logical_path(path, self.settings.max_path_depth)
        if path == "/":
            raise AppError(ErrorCode.PATH_INVALID, "Cannot create the root directory.", 400)
        existing = await self.files.get_by_path(user.id, path)
        if existing:
            raise AppError(ErrorCode.CONFLICT, "A file or folder already exists at this path.", 409)
        parent_path, name = split_name(path)
        parent = await self._ensure_dir(user, parent_path)
        await self._enforce_file_count(user)
        item = FileRecord(
            owner_id=user.id,
            parent_id=parent.id if parent else None,
            name=name,
            logical_path=path,
            is_dir=True,
        )
        await self.files.add(item)
        await self.audit.add(AuditEvent.MKDIR, "ok", user.id, path, ip)
        await hub.send_user(
            user.id,
            WSEvent(type=EventType.FILE_CREATED, payload={"file_id": item.id, "path": path, "is_dir": True}),
        )
        return item

    async def _ensure_dir(self, user: User, path: str) -> FileRecord | None:
        path = safe_logical_path(path, self.settings.max_path_depth)
        if path == "/":
            return None
        item = await self.files.get_by_path(user.id, path)
        if item and item.is_dir:
            return item
        if item and not item.is_dir:
            raise AppError(ErrorCode.CONFLICT, "Parent path is a file.", 409)
        parent_path, name = split_name(path)
        parent = await self._ensure_dir(user, parent_path)
        item = FileRecord(
            owner_id=user.id,
            parent_id=parent.id if parent else None,
            name=name,
            logical_path=path,
            is_dir=True,
        )
        return await self.files.add(item)

    async def list_dir(self, user: User, path: str) -> list[FileRecord]:
        path = safe_logical_path(path, self.settings.max_path_depth)
        parent_id = None
        if path != "/":
            parent = await self.files.get_by_path(user.id, path)
            if parent is None or not parent.is_dir:
                raise AppError(ErrorCode.FILE_NOT_FOUND, "Directory does not exist.", 404)
            parent_id = parent.id
        return await self.files.children(user.id, parent_id)

    async def rename(self, user: User, file_id: str, new_name: str, ip: str | None) -> FileRecord:
        item = await self.ensure_owned(user, file_id)
        new_name = safe_name(new_name, self.settings.max_filename_length)
        parent = parent_logical_path(item.logical_path)
        new_path = join_logical(parent, new_name)
        clash = await self.files.get_by_path(user.id, new_path)
        if clash:
            raise AppError(ErrorCode.CONFLICT, "Target name already exists.", 409)
        old = item.logical_path
        await self._relocate(user, item, new_path, new_name)
        await self.audit.add(AuditEvent.FILE_RENAME, "ok", user.id, new_path, ip, {"from": old})
        await hub.send_user(
            user.id,
            WSEvent(
                type=EventType.FILE_RENAMED,
                payload={"file_id": item.id, "path": new_path, "from": old, "version": item.version},
            ),
        )
        return item

    async def move(self, user: User, file_id: str, dest_dir: str, ip: str | None) -> FileRecord:
        item = await self.ensure_owned(user, file_id)
        dest_dir = safe_logical_path(dest_dir, self.settings.max_path_depth)
        new_path = join_logical(dest_dir, item.name)
        if new_path == item.logical_path:
            return item
        if item.is_dir and (new_path == item.logical_path or new_path.startswith(item.logical_path + "/")):
            raise AppError(ErrorCode.PATH_INVALID, "Cannot move a folder into itself.", 400)
        clash = await self.files.get_by_path(user.id, new_path)
        if clash:
            raise AppError(ErrorCode.CONFLICT, "Target already exists.", 409)
        await self._ensure_dir(user, dest_dir)
        old = item.logical_path
        await self._relocate(user, item, new_path, item.name)
        await self.audit.add(AuditEvent.FILE_MOVE, "ok", user.id, new_path, ip, {"from": old})
        await hub.send_user(
            user.id,
            WSEvent(type=EventType.FILE_MOVED, payload={"file_id": item.id, "path": new_path, "from": old}),
        )
        return item

    async def _relocate(self, user: User, item: FileRecord, new_path: str, new_name: str) -> None:
        old_path = item.logical_path
        dest_parent = await self.files.get_by_path(user.id, parent_logical_path(new_path))
        item.name = new_name
        item.logical_path = new_path
        item.parent_id = dest_parent.id if dest_parent else None
        item.updated_at = datetime.utcnow()
        if item.is_dir:
            descendants = await self.files.descendants(user.id, old_path)
            for child in descendants:
                if child.id == item.id:
                    continue
                suffix = child.logical_path[len(old_path) :]
                child.logical_path = new_path + suffix
                child.updated_at = datetime.utcnow()

    async def copy(self, user: User, file_id: str, dest_dir: str, name: str | None, ip: str | None) -> FileRecord:
        item = await self.ensure_owned(user, file_id)
        dest_dir = safe_logical_path(dest_dir, self.settings.max_path_depth)
        name = safe_name(name or item.name)
        new_path = join_logical(dest_dir, name)
        if await self.files.get_by_path(user.id, new_path):
            raise AppError(ErrorCode.CONFLICT, "Target already exists.", 409)
        parent = await self._ensure_dir(user, dest_dir)
        await self._enforce_file_count(user)
        if item.is_dir:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Copying directories is not supported.", 400)
        clone = FileRecord(
            owner_id=user.id,
            parent_id=parent.id if parent else None,
            name=name,
            logical_path=new_path,
            is_dir=False,
            size=item.size,
            mime_type=item.mime_type,
            content_hash=item.content_hash,
            blob_id=item.blob_id,
            version=1,
        )
        await self.files.add(clone)
        if item.blob_id:
            blob = await self.blobs.get(item.blob_id)
            if blob:
                blob.ref_count += 1
                await self.versions.add(
                    FileVersion(
                        file_id=clone.id,
                        blob_id=blob.id,
                        version=1,
                        size=item.size,
                        content_hash=item.content_hash or "",
                        created_by=user.id,
                    )
                )
        await self.audit.add(AuditEvent.FILE_COPY, "ok", user.id, new_path, ip)
        await hub.send_user(
            user.id, WSEvent(type=EventType.FILE_CREATED, payload={"file_id": clone.id, "path": new_path})
        )
        return clone

    async def delete(self, user: User, file_id: str, ip: str | None) -> None:
        item = await self.ensure_owned(user, file_id)
        path = item.logical_path
        to_remove = [item]
        if item.is_dir:
            to_remove = await self.files.descendants(user.id, item.logical_path)
        for node in sorted(to_remove, key=lambda n: len(n.logical_path), reverse=True):
            if node.blob_id:
                blob = await self.blobs.get(node.blob_id)
                if blob:
                    blob.ref_count = max(0, blob.ref_count - 1)
                    user.storage_used = max(0, user.storage_used - node.size)
            await self.files.delete(node)
        await self.audit.add(AuditEvent.FILE_DELETE, "ok", user.id, path, ip)
        await hub.send_user(user.id, WSEvent(type=EventType.FILE_DELETED, payload={"path": path}))

    async def search(self, user: User, **kwargs) -> list[FileRecord]:
        if kwargs.get("directory"):
            kwargs["directory"] = safe_logical_path(kwargs["directory"], self.settings.max_path_depth)
        return await self.files.search(user.id, **kwargs)

    async def versions_for(self, user: User, file_id: str) -> list[FileVersionView]:
        item = await self.ensure_owned(user, file_id)
        rows = await self.versions.list_for_file(item.id)
        return [
            FileVersionView(
                version=row.version,
                size=row.size,
                content_hash=row.content_hash,
                created_at=row.created_at,
                created_by=row.created_by,
            )
            for row in rows
        ]

    async def restore(self, user: User, file_id: str, version: int, ip: str | None) -> FileRecord:
        item = await self.ensure_owned(user, file_id)
        row = await self.versions.get(item.id, version)
        if row is None:
            raise AppError(ErrorCode.NOT_FOUND, "Version does not exist.", 404)
        old_blob = item.blob_id
        item.blob_id = row.blob_id
        item.size = row.size
        item.content_hash = row.content_hash
        item.version += 1
        item.updated_at = datetime.utcnow()
        blob = await self.blobs.get(row.blob_id)
        if blob:
            blob.ref_count += 1
        await self.versions.add(
            FileVersion(
                file_id=item.id,
                blob_id=row.blob_id,
                version=item.version,
                size=row.size,
                content_hash=row.content_hash,
                created_by=user.id,
            )
        )
        if old_blob:
            previous = await self.blobs.get(old_blob)
            if previous:
                previous.ref_count = max(0, previous.ref_count - 1)
        await self._trim_versions(item.id)
        await self.audit.add(AuditEvent.FILE_RESTORE, "ok", user.id, item.logical_path, ip, {"version": version})
        await hub.send_user(
            user.id,
            WSEvent(
                type=EventType.FILE_UPDATED,
                payload={"file_id": item.id, "path": item.logical_path, "version": item.version},
            ),
        )
        return item

    async def attach_blob(
        self,
        user: User,
        logical_path: str,
        blob: Blob,
        size: int,
        content_hash: str,
        mime_type: str | None,
        filename: str,
    ) -> FileRecord:
        logical_path = safe_logical_path(logical_path, self.settings.max_path_depth)
        parent_path, name = split_name(logical_path)
        parent = await self._ensure_dir(user, parent_path)
        existing = await self.files.get_by_path(user.id, logical_path)
        mime = mime_type or detect_mime(filename)
        if existing is None:
            await self._enforce_file_count(user)
            existing = FileRecord(
                owner_id=user.id,
                parent_id=parent.id if parent else None,
                name=name,
                logical_path=logical_path,
                is_dir=False,
                size=size,
                mime_type=mime,
                content_hash=content_hash,
                blob_id=blob.id,
                version=1,
            )
            await self.files.add(existing)
            user.storage_used += size
            event = EventType.FILE_CREATED
        else:
            if existing.is_dir:
                raise AppError(ErrorCode.CONFLICT, "A directory exists at this path.", 409)
            if existing.blob_id:
                old = await self.blobs.get(existing.blob_id)
                if old:
                    old.ref_count = max(0, old.ref_count - 1)
            user.storage_used = max(0, user.storage_used - existing.size) + size
            existing.size = size
            existing.mime_type = mime
            existing.content_hash = content_hash
            existing.blob_id = blob.id
            existing.version += 1
            existing.updated_at = datetime.utcnow()
            event = EventType.FILE_UPDATED
        blob.ref_count += 0 if existing.version > 1 else 0
        await self.versions.add(
            FileVersion(
                file_id=existing.id,
                blob_id=blob.id,
                version=existing.version,
                size=size,
                content_hash=content_hash,
                created_by=user.id,
            )
        )
        await self._trim_versions(existing.id)
        await hub.send_user(
            user.id,
            WSEvent(
                type=event,
                payload={"file_id": existing.id, "path": existing.logical_path, "version": existing.version},
            ),
        )
        return existing

    async def _trim_versions(self, file_id: str) -> None:
        rows = await self.versions.list_for_file(file_id)
        extra = rows[self.settings.version_retention :]
        for row in extra:
            blob = await self.blobs.get(row.blob_id)
            if blob:
                blob.ref_count = max(0, blob.ref_count - 1)
            await self.session.delete(row)

    async def _enforce_file_count(self, user: User) -> None:
        count = await self.files.count_for_user(user.id)
        if count >= self.settings.max_files_per_user:
            raise AppError(ErrorCode.QUOTA_EXCEEDED, "File count quota exceeded.", 400)

    async def type_distribution(self, user: User) -> dict[str, int]:
        files = await self.files.all_files(user.id)
        dist: dict[str, int] = {}
        for item in files:
            key = (item.mime_type or "unknown").split("/")[0]
            dist[key] = dist.get(key, 0) + 1
        return dist
