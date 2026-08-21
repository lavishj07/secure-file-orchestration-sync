from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from server.config import Settings
from server.main import create_app


def _key() -> str:
    return base64.b64encode(b"0" * 32).decode()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'sfos.db'}",
        encryption_key=_key(),
        tls_enabled=False,
        allow_insecure_http=True,
        data_dir=tmp_path,
        blob_dir=tmp_path / "blobs",
        staging_dir=tmp_path / "staging",
        log_dir=tmp_path / "logs",
        registration_enabled=True,
        login_attempt_threshold=5,
        lockout_minutes=15,
        max_file_size=10 * 1024 * 1024,
        max_storage_per_user=50 * 1024 * 1024,
        chunk_size=1024,
        rate_limit_login=100,
        rate_limit_api=1000,
        rate_limit_upload_init=100,
        rate_limit_download=100,
    )


@pytest_asyncio.fixture
async def client(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    from server.main import lifespan
    async with lifespan(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


async def register_and_login(
    client: AsyncClient, username: str = "alice", password: str = "AlicePass!23"
) -> str:
    await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": password,
            "accept_terms": True,
        },
    )
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password, "remember": False},
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]
