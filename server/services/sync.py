from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.errors import AppError
from server.models import User
from server.repositories import AuditRepository, FileRepository, SyncRepository
from server.security.rbac import safe_logical_path
from shared.constants import AuditEvent, ErrorCode, SyncStatus
from shared.schemas import ConflictResolveRequest, SyncEntry


class SyncService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.files = FileRepository(session)
        self.sync = SyncRepository(session)
        self.audit = AuditRepository(session)

    async def manifest(self, user: User) -> list[dict[str, Any]]:
        records = await self.files.all_files(user.id)
        return [
            {
                "file_id": item.id,
                "path": item.logical_path,
                "size": item.size,
                "hash": item.content_hash,
                "version": item.version,
                "modified_at": item.updated_at.isoformat() if item.updated_at else None,
            }
            for item in records
        ]

    async def compare(self, user: User, entries: list[dict[str, Any]]) -> list[SyncEntry]:
        remote = {item.logical_path: item for item in await self.files.all_files(user.id)}
        local_paths = set()
        results: list[SyncEntry] = []
        for raw in entries:
            path = safe_logical_path(str(raw.get("path", "")), self.settings.max_path_depth)
            local_paths.add(path)
            local_hash = raw.get("hash")
            local_mtime = _parse_dt(raw.get("modified_at"))
            local_size = raw.get("size")
            rem = remote.get(path)
            status = self._classify(local_hash, rem)
            if status == SyncStatus.CONFLICT:
                await self.sync.mark_conflict(user.id, path)
                await self.audit.add(AuditEvent.CONFLICT, "detected", user.id, path)
            results.append(
                SyncEntry(
                    logical_path=path,
                    local_hash=local_hash,
                    remote_hash=rem.content_hash if rem else None,
                    local_mtime=local_mtime,
                    remote_mtime=rem.updated_at if rem else None,
                    local_size=local_size,
                    remote_size=rem.size if rem else None,
                    local_version=raw.get("version"),
                    remote_version=rem.version if rem else None,
                    status=status,
                )
            )
        for path, rem in remote.items():
            if path not in local_paths:
                results.append(
                    SyncEntry(
                        logical_path=path,
                        remote_hash=rem.content_hash,
                        remote_mtime=rem.updated_at,
                        remote_size=rem.size,
                        remote_version=rem.version,
                        status=SyncStatus.REMOTE_ONLY,
                    )
                )
        await self.audit.add(AuditEvent.SYNC, "compared", user.id)
        return results

    def _classify(self, local_hash: str | None, rem) -> str:
        if rem is None:
            return SyncStatus.LOCAL_ONLY
        if not local_hash:
            return SyncStatus.REMOTE_ONLY
        if local_hash == rem.content_hash:
            return SyncStatus.UNCHANGED
        # Both exist and hashes differ: true conflict if both diverged from last sync.
        # Without a shared ancestor we conservatively mark CONFLICT rather than last-write-wins.
        return SyncStatus.CONFLICT

    async def resolve(self, user: User, body: ConflictResolveRequest) -> dict[str, str]:
        path = safe_logical_path(body.logical_path, self.settings.max_path_depth)
        rem = await self.files.get_by_path(user.id, path)
        if rem is None and body.resolution == "keep_remote":
            raise AppError(ErrorCode.FILE_NOT_FOUND, "Remote file no longer exists.", 404)
        await self.audit.add(
            AuditEvent.CONFLICT, body.resolution, user.id, path, metadata={"resolution": body.resolution}
        )
        if rem:
            await self.sync.upsert(user.id, path, rem.content_hash, rem.version)
        return {"status": "ok", "resolution": body.resolution, "path": path}


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None
