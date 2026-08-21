from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.errors import AppError
from server.metrics import snapshot
from server.models import Session, User
from server.repositories import (
    AuditRepository,
    ConfigRepository,
    SessionRepository,
    UserRepository,
    session_expiry,
)
from server.security.passwords import (
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    password_strength,
    verify_password,
)
from server.websocket.hub import hub
from shared.constants import AuditEvent, ErrorCode, Role
from shared.schemas import UserPublic


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.sessions = SessionRepository(session)
        self.audit = AuditRepository(session)
        self.config = ConfigRepository(session)

    async def limits(self):
        cfg = await self.config.get()
        return cfg

    async def register(self, username: str, email: str, password: str, ip: str | None) -> User:
        cfg = await self.config.get()
        if cfg and not cfg.registration_enabled:
            raise AppError(ErrorCode.REGISTRATION_DISABLED, "Public registration is disabled.", 403)
        if await self.users.get_by_username(username):
            raise AppError(ErrorCode.CONFLICT, "Username is already taken.", 409)
        if await self.users.get_by_email(email):
            raise AppError(ErrorCode.CONFLICT, "Email is already registered.", 409)
        score, _ = password_strength(password)
        if score < 3:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "Password is too weak. Use mixed case, digits, and a symbol.",
                400,
            )
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(password),
            role=Role.USER,
        )
        await self.users.add(user)
        await self.audit.add(AuditEvent.LOGIN_SUCCESS, "registered", user.id, ip_address=ip)
        return user

    async def login(
        self, username: str, password: str, remember: bool, ip: str | None, user_agent: str | None
    ) -> tuple[str, Session, User]:
        user = await self.users.get_by_username(username)
        threshold = self.settings.login_attempt_threshold
        cfg = await self.config.get()
        if cfg:
            threshold = cfg.login_attempt_threshold
        locked = user.locked_until if user else None
        if locked and locked.tzinfo is not None:
            locked = locked.replace(tzinfo=None)
        if user and locked and locked > datetime.utcnow():
            await self.audit.add(AuditEvent.ACCOUNT_LOCKED, "denied", user.id, ip_address=ip)
            await self.session.commit()
            raise AppError(ErrorCode.ACCOUNT_LOCKED, "Account is temporarily locked.", 423)
        if user is None or not verify_password(password, user.password_hash):
            snapshot.record_auth_failure()
            if user:
                user.failed_logins += 1
                if user.failed_logins >= threshold:
                    user.locked_until = datetime.utcnow() + timedelta(
                        minutes=self.settings.lockout_minutes
                    )
                    await self.audit.add(AuditEvent.ACCOUNT_LOCKED, "locked", user.id, ip_address=ip)
                await self.audit.add(AuditEvent.LOGIN_FAILURE, "invalid_password", user.id, ip_address=ip)
            else:
                await self.audit.add(AuditEvent.LOGIN_FAILURE, "unknown_user", ip_address=ip)
            await self.session.commit()
            raise AppError(ErrorCode.UNAUTHORIZED, "Invalid username or password.", 401)
        if not user.is_active:
            raise AppError(ErrorCode.FORBIDDEN, "Account is disabled.", 403)
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.failed_logins = 0
        user.locked_until = None
        user.last_login_at = datetime.utcnow()
        timeout = self.settings.session_timeout_minutes
        if cfg:
            timeout = cfg.session_timeout_minutes
        if remember:
            timeout = max(timeout, 60 * 24 * 14)
        token = new_session_token()
        item = Session(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=session_expiry(timeout),
            ip_address=ip,
            user_agent=(user_agent or "")[:255],
        )
        await self.sessions.add(item)
        await self.audit.add(AuditEvent.LOGIN_SUCCESS, "ok", user.id, ip_address=ip)
        return token, item, user

    async def authenticate(self, token: str) -> tuple[User, Session]:
        session = await self.sessions.get_by_token_hash(hash_token(token))
        if session is None or session.revoked or session.expires_at <= datetime.utcnow():
            raise AppError(ErrorCode.SESSION_EXPIRED, "Session is invalid or expired.", 401)
        user = await self.users.get_by_id(session.user_id)
        if user is None or not user.is_active:
            raise AppError(ErrorCode.UNAUTHORIZED, "Session is invalid or expired.", 401)
        session.last_seen_at = datetime.utcnow()
        idle = self.settings.refresh_idle_minutes
        session.expires_at = max(session.expires_at, datetime.utcnow() + timedelta(minutes=idle))
        return user, session

    async def logout(self, session: Session, ip: str | None) -> None:
        session.revoked = True
        await self.audit.add(AuditEvent.LOGOUT, "ok", session.user_id, ip_address=ip)

    async def change_password(self, user: User, current: str, new: str, ip: str | None) -> None:
        if not verify_password(current, user.password_hash):
            raise AppError(ErrorCode.UNAUTHORIZED, "Current password is incorrect.", 401)
        score, _ = password_strength(new)
        if score < 3:
            raise AppError(ErrorCode.VALIDATION_ERROR, "New password is too weak.", 400)
        user.password_hash = hash_password(new)
        items = await self.sessions.list_for_user(user.id)
        for item in items:
            item.revoked = True
        await self.audit.add(AuditEvent.PASSWORD_CHANGE, "ok", user.id, ip_address=ip)
        await hub.send_session_expired(user.id)

    async def to_public(self, user: User) -> UserPublic:
        return UserPublic.model_validate(user)
