from __future__ import annotations

import pytest

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_register_and_login(client):
    token = await register_and_login(client)
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "alice"


@pytest.mark.asyncio
async def test_invalid_login(client):
    await register_and_login(client)
    response = await client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong-password-1", "remember": False}
    )
    assert response.status_code == 401
    assert response.json()["error_code"] == "UNAUTHORIZED"


@pytest.mark.asyncio
async def test_account_lockout(client):
    await register_and_login(client)
    for _ in range(5):
        await client.post(
            "/api/v1/auth/login", json={"username": "alice", "password": "nope-nope-12", "remember": False}
        )
    response = await client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "AlicePass!23", "remember": False}
    )
    assert response.status_code == 423
    assert response.json()["error_code"] == "ACCOUNT_LOCKED"


@pytest.mark.asyncio
async def test_unauthorized_without_token(client):
    response = await client.get("/api/v1/files")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_invalidates_session(client):
    token = await register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 200
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 401
