from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.errors import AppError
from server.metrics import snapshot, uptime_seconds
from server.models import User
from server.repositories import (
    AuditRepository,
    ConfigRepository,
    FileRepository,
    SessionRepository,
    UserRepository,
)
from server.security.rbac import require_role
from server.websocket.hub import hub
from shared.constants import AuditEvent, ErrorCode, Role
from shared.schemas import AdminConfigView


class AdminService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.sessions = SessionRepository(session)
        self.audit = AuditRepository(session)
        self.config = ConfigRepository(session)
        self.files = FileRepository(session)

    def _admin(self, user: User) -> None:
        require_role(user.role, Role.ADMIN)

    async def overview(self, actor: User) -> dict:
        self._admin(actor)
        since = datetime.utcnow() - timedelta(hours=24)
        cfg = await self.config.get()
        return {
            "total_users": await self.users.count(),
            "active_users": await self.users.active_count(),
            "active_sessions": len(await self.sessions.list_active()),
            "websocket_clients": hub.count(),
            "failed_logins_24h": await self.audit.count_since(AuditEvent.LOGIN_FAILURE, since),
            "metrics": snapshot.as_dict(),
            "uptime_seconds": uptime_seconds(),
            "registration_enabled": cfg.registration_enabled if cfg else True,
        }

    async def list_users(self, actor: User) -> list[User]:
        self._admin(actor)
        return await self.users.list_users()

    async def set_user_active(self, actor: User, user_id: str, active: bool, ip: str | None) -> User:
        self._admin(actor)
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise AppError(ErrorCode.NOT_FOUND, "User does not exist.", 404)
        if target.id == actor.id and not active:
            raise AppError(ErrorCode.FORBIDDEN, "You cannot disable your own account.", 403)
        target.is_active = active
        if not active:
            for sess in await self.sessions.list_for_user(target.id):
                sess.revoked = True
            await self.audit.add(AuditEvent.USER_DISABLED, "ok", actor.id, target.id, ip)
        return target

    async def audit_logs(self, actor: User, event: str | None = None):
        self._admin(actor)
        return await self.audit.list_recent(200, event)

    async def active_sessions(self, actor: User):
        self._admin(actor)
        return await self.sessions.list_active()

    async def get_config(self, actor: User) -> AdminConfigView:
        self._admin(actor)
        cfg = await self.config.get()
        if cfg is None:
            return AdminConfigView(
                max_file_size=self.settings.max_file_size,
                max_storage_per_user=self.settings.max_storage_per_user,
                max_concurrent_transfers=self.settings.max_concurrent_transfers,
                session_timeout_minutes=self.settings.session_timeout_minutes,
                login_attempt_threshold=self.settings.login_attempt_threshold,
                rate_limit_login=self.settings.rate_limit_login,
                rate_limit_api=self.settings.rate_limit_api,
                registration_enabled=self.settings.registration_enabled,
            )
        return AdminConfigView.model_validate(cfg)

    async def update_config(self, actor: User, data: AdminConfigView, ip: str | None) -> AdminConfigView:
        self._admin(actor)
        if data.max_file_size < 1024 or data.max_storage_per_user < 1024:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Limits are too small.", 400)
        item = await self.config.upsert(**data.model_dump())
        self.settings.max_file_size = item.max_file_size
        self.settings.max_storage_per_user = item.max_storage_per_user
        self.settings.max_concurrent_transfers = item.max_concurrent_transfers
        self.settings.session_timeout_minutes = item.session_timeout_minutes
        self.settings.login_attempt_threshold = item.login_attempt_threshold
        self.settings.rate_limit_login = item.rate_limit_login
        self.settings.rate_limit_api = item.rate_limit_api
        self.settings.registration_enabled = item.registration_enabled
        await self.audit.add(AuditEvent.CONFIG_CHANGE, "ok", actor.id, ip_address=ip)
        return AdminConfigView.model_validate(item)
