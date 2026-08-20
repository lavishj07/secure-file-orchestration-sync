from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings
from server.models import AuditLog, FileRecord, SystemConfig, Transfer, User
from server.security.passwords import hash_password
from shared.constants import Role


DEMO_ADMIN_PASSWORD = "AdminDemo!234"  # development-only
DEMO_USER_PASSWORD = "UserDemo!2345"  # development-only


async def seed_if_empty(session: AsyncSession, settings: Settings) -> None:
    from sqlalchemy import select

    existing = await session.execute(select(User).limit(1))
    cfg = await session.get(SystemConfig, 1)
    if cfg is None:
        session.add(
            SystemConfig(
                id=1,
                max_file_size=settings.max_file_size,
                max_storage_per_user=settings.max_storage_per_user,
                max_concurrent_transfers=settings.max_concurrent_transfers,
                session_timeout_minutes=settings.session_timeout_minutes,
                login_attempt_threshold=settings.login_attempt_threshold,
                rate_limit_login=settings.rate_limit_login,
                rate_limit_api=settings.rate_limit_api,
                registration_enabled=settings.registration_enabled,
            )
        )
        await session.flush()
    if existing.scalar_one_or_none() is not None:
        return
    if settings.app_env in {"production", "test"}:
        return

    admin = User(
        username="admin",
        email="admin@localhost",
        password_hash=hash_password(DEMO_ADMIN_PASSWORD),
        role=Role.ADMIN,
    )
    user = User(
        username="demo",
        email="demo@localhost",
        password_hash=hash_password(DEMO_USER_PASSWORD),
        role=Role.USER,
    )
    session.add_all([admin, user])
    await session.flush()

    folder = FileRecord(
        owner_id=user.id,
        parent_id=None,
        name="Welcome",
        logical_path="/Welcome",
        is_dir=True,
    )
    session.add(folder)
    await session.flush()
    note = FileRecord(
        owner_id=user.id,
        parent_id=folder.id,
        name="readme.txt",
        logical_path="/Welcome/readme.txt",
        is_dir=False,
        size=0,
        mime_type="text/plain",
        version=0,
    )
    session.add(note)
    session.add(
        Transfer(
            user_id=user.id,
            direction="upload",
            status="completed",
            filename="readme.txt",
            logical_path="/Welcome/readme.txt",
            bytes_total=0,
            bytes_done=0,
            chunk_size=settings.chunk_size,
            total_chunks=0,
            received_bitmap="[]",
        )
    )
    session.add(
        AuditLog(
            user_id=admin.id,
            event="LOGIN_SUCCESS",
            result="seed",
            resource=None,
            ip_address="127.0.0.1",
            metadata_json=json.dumps({"note": "development seed"}),
            created_at=datetime.utcnow(),
        )
    )
