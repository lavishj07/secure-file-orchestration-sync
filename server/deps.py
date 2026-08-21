from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings, get_settings
from server.db import session_factory
from server.errors import AppError
from server.models import Session, User
from server.security.rate_limit import client_ip, limiter
from server.services.admin import AdminService
from server.services.auth import AuthService
from server.services.files import FileService
from server.services.sync import SyncService
from server.services.transfers import TransferService
from server.storage.blobs import EncryptedBlobStore
from shared.constants import ErrorCode


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


def settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def store_dep(request: Request) -> EncryptedBlobStore:
    return request.app.state.blob_store


async def auth_service(
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> AuthService:
    return AuthService(session, settings)


async def file_service(
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> FileService:
    return FileService(session, settings, request.app.state.blob_store)


async def transfer_service(
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    files: FileService = Depends(file_service),
) -> TransferService:
    return TransferService(session, settings, request.app.state.blob_store, files)


async def sync_service(
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> SyncService:
    return SyncService(session, settings)


async def admin_service(
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
) -> AdminService:
    return AdminService(session, settings)


async def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    auth: AuthService = Depends(auth_service),
    settings: Settings = Depends(settings_dep),
) -> tuple[User, Session]:
    limiter.check(f"api:{client_ip(request)}", settings.rate_limit_api)
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(ErrorCode.UNAUTHORIZED, "Missing session token.", 401)
    token = authorization.split(" ", 1)[1].strip()
    return await auth.authenticate(token)
