from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.models import (
    AuditLog,
    Blob,
    FileRecord,
    FileVersion,
    Session,
    SyncState,
    SystemConfig,
    Transfer,
    User,
)


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: str) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_username(self, username: str) -> User | None:
        result = await self.session.execute(select(User).where(User.username == username))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def add(self, user: User) -> User:
        self.session.add(user)
        await self.session.flush()
        return user

    async def list_users(self, offset: int = 0, limit: int = 50) -> list[User]:
        result = await self.session.execute(
            select(User).order_by(User.created_at.desc()).offset(offset).limit(limit)
        )
        return list(result.scalars())

    async def count(self) -> int:
        result = await self.session.execute(select(func.count(User.id)))
        return int(result.scalar_one())

    async def active_count(self) -> int:
        result = await self.session.execute(select(func.count(User.id)).where(User.is_active.is_(True)))
        return int(result.scalar_one())


class SessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, item: Session) -> Session:
        self.session.add(item)
        await self.session.flush()
        return item

    async def get_by_token_hash(self, token_hash: str) -> Session | None:
        result = await self.session.execute(select(Session).where(Session.token_hash == token_hash))
        return result.scalar_one_or_none()

    async def list_for_user(self, user_id: str) -> list[Session]:
        result = await self.session.execute(
            select(Session)
            .where(Session.user_id == user_id, Session.revoked.is_(False))
            .order_by(desc(Session.created_at))
        )
        return list(result.scalars())

    async def list_active(self) -> list[Session]:
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Session).where(Session.revoked.is_(False), Session.expires_at > now)
        )
        return list(result.scalars())

    async def revoke_others(self, user_id: str, keep_id: str) -> int:
        items = await self.list_for_user(user_id)
        count = 0
        for item in items:
            if item.id != keep_id:
                item.revoked = True
                count += 1
        return count


class FileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, file_id: str) -> FileRecord | None:
        return await self.session.get(FileRecord, file_id)

    async def get_by_path(self, owner_id: str, logical_path: str) -> FileRecord | None:
        result = await self.session.execute(
            select(FileRecord).where(
                FileRecord.owner_id == owner_id, FileRecord.logical_path == logical_path
            )
        )
        return result.scalar_one_or_none()

    async def children(self, owner_id: str, parent_id: str | None) -> list[FileRecord]:
        stmt: Select[tuple[FileRecord]]
        if parent_id is None:
            stmt = select(FileRecord).where(
                FileRecord.owner_id == owner_id, FileRecord.parent_id.is_(None)
            )
        else:
            stmt = select(FileRecord).where(
                FileRecord.owner_id == owner_id, FileRecord.parent_id == parent_id
            )
        result = await self.session.execute(stmt.order_by(FileRecord.is_dir.desc(), FileRecord.name))
        return list(result.scalars())

    async def add(self, item: FileRecord) -> FileRecord:
        self.session.add(item)
        await self.session.flush()
        return item

    async def delete(self, item: FileRecord) -> None:
        await self.session.delete(item)

    async def search(
        self,
        owner_id: str,
        q: str | None = None,
        extension: str | None = None,
        min_size: int | None = None,
        max_size: int | None = None,
        directory: str | None = None,
        limit: int = 100,
    ) -> list[FileRecord]:
        stmt = select(FileRecord).where(FileRecord.owner_id == owner_id, FileRecord.is_dir.is_(False))
        if q:
            stmt = stmt.where(FileRecord.name.ilike(f"%{q}%"))
        if extension:
            ext = extension if extension.startswith(".") else f".{extension}"
            stmt = stmt.where(FileRecord.name.ilike(f"%{ext}"))
        if min_size is not None:
            stmt = stmt.where(FileRecord.size >= min_size)
        if max_size is not None:
            stmt = stmt.where(FileRecord.size <= max_size)
        if directory:
            prefix = directory.rstrip("/") + "/"
            stmt = stmt.where(FileRecord.logical_path.startswith(prefix))
        result = await self.session.execute(stmt.order_by(FileRecord.updated_at.desc()).limit(limit))
        return list(result.scalars())

    async def count_for_user(self, owner_id: str) -> int:
        result = await self.session.execute(
            select(func.count(FileRecord.id)).where(FileRecord.owner_id == owner_id)
        )
        return int(result.scalar_one())

    async def largest(self, owner_id: str, limit: int = 5) -> list[FileRecord]:
        result = await self.session.execute(
            select(FileRecord)
            .where(FileRecord.owner_id == owner_id, FileRecord.is_dir.is_(False))
            .order_by(FileRecord.size.desc())
            .limit(limit)
        )
        return list(result.scalars())

    async def all_files(self, owner_id: str) -> list[FileRecord]:
        result = await self.session.execute(
            select(FileRecord).where(FileRecord.owner_id == owner_id, FileRecord.is_dir.is_(False))
        )
        return list(result.scalars())

    async def descendants(self, owner_id: str, prefix: str) -> list[FileRecord]:
        like = prefix.rstrip("/") + "/%"
        result = await self.session.execute(
            select(FileRecord).where(
                FileRecord.owner_id == owner_id,
                (FileRecord.logical_path == prefix) | FileRecord.logical_path.like(like),
            )
        )
        return list(result.scalars())


class BlobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, blob_id: str) -> Blob | None:
        return await self.session.get(Blob, blob_id)

    async def get_by_hash(self, content_hash: str) -> Blob | None:
        result = await self.session.execute(select(Blob).where(Blob.content_hash == content_hash))
        return result.scalar_one_or_none()

    async def add(self, blob: Blob) -> Blob:
        self.session.add(blob)
        await self.session.flush()
        return blob


class VersionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_file(self, file_id: str) -> list[FileVersion]:
        result = await self.session.execute(
            select(FileVersion)
            .where(FileVersion.file_id == file_id)
            .order_by(FileVersion.version.desc())
        )
        return list(result.scalars())

    async def get(self, file_id: str, version: int) -> FileVersion | None:
        result = await self.session.execute(
            select(FileVersion).where(FileVersion.file_id == file_id, FileVersion.version == version)
        )
        return result.scalar_one_or_none()

    async def add(self, item: FileVersion) -> FileVersion:
        self.session.add(item)
        await self.session.flush()
        return item


class TransferRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, item: Transfer) -> Transfer:
        self.session.add(item)
        await self.session.flush()
        return item

    async def get(self, transfer_id: str) -> Transfer | None:
        return await self.session.get(Transfer, transfer_id)

    async def list_for_user(self, user_id: str, limit: int = 50) -> list[Transfer]:
        result = await self.session.execute(
            select(Transfer)
            .where(Transfer.user_id == user_id)
            .order_by(Transfer.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars())

    async def active_count(self, user_id: str) -> int:
        result = await self.session.execute(
            select(func.count(Transfer.id)).where(
                Transfer.user_id == user_id,
                Transfer.status.in_(("pending", "in_progress")),
            )
        )
        return int(result.scalar_one())


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(
        self,
        event: str,
        result: str,
        user_id: str | None = None,
        resource: str | None = None,
        ip_address: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        item = AuditLog(
            event=event,
            result=result,
            user_id=user_id,
            resource=resource,
            ip_address=ip_address,
            metadata_json=json.dumps(metadata or {}),
        )
        self.session.add(item)
        await self.session.flush()
        return item

    async def list_recent(self, limit: int = 100, event: str | None = None) -> list[AuditLog]:
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
        if event:
            stmt = select(AuditLog).where(AuditLog.event == event).order_by(AuditLog.created_at.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars())

    async def count_since(self, event: str, since: datetime) -> int:
        result = await self.session.execute(
            select(func.count(AuditLog.id)).where(AuditLog.event == event, AuditLog.created_at >= since)
        )
        return int(result.scalar_one())


class SyncRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(self, user_id: str, logical_path: str, content_hash: str | None, version: int) -> SyncState:
        result = await self.session.execute(
            select(SyncState).where(SyncState.user_id == user_id, SyncState.logical_path == logical_path)
        )
        item = result.scalar_one_or_none()
        if item is None:
            item = SyncState(
                user_id=user_id,
                logical_path=logical_path,
                content_hash=content_hash,
                version=version,
                last_synced_at=datetime.utcnow(),
            )
            self.session.add(item)
        else:
            item.content_hash = content_hash
            item.version = version
            item.last_synced_at = datetime.utcnow()
            item.conflict = False
        await self.session.flush()
        return item

    async def mark_conflict(self, user_id: str, logical_path: str) -> None:
        result = await self.session.execute(
            select(SyncState).where(SyncState.user_id == user_id, SyncState.logical_path == logical_path)
        )
        item = result.scalar_one_or_none()
        if item:
            item.conflict = True

    async def list_for_user(self, user_id: str) -> list[SyncState]:
        result = await self.session.execute(select(SyncState).where(SyncState.user_id == user_id))
        return list(result.scalars())


class ConfigRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self) -> SystemConfig | None:
        return await self.session.get(SystemConfig, 1)

    async def upsert(self, **kwargs: Any) -> SystemConfig:
        item = await self.get()
        if item is None:
            item = SystemConfig(id=1, **kwargs)
            self.session.add(item)
        else:
            for key, value in kwargs.items():
                setattr(item, key, value)
            item.updated_at = datetime.utcnow()
        await self.session.flush()
        return item


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def session_expiry(minutes: int) -> datetime:
    return datetime.utcnow() + timedelta(minutes=minutes)
