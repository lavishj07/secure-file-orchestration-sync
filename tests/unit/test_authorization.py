from __future__ import annotations

import pytest

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_user_cannot_access_another_users_file(client):
    alice = await register_and_login(client, "alice")
    bob = await register_and_login(client, "bob", "BobPass!2345")
    mkdir = await client.post(
        "/api/v1/files/mkdir",
        headers={"Authorization": f"Bearer {alice}"},
        json={"path": "/vault"},
    )
    assert mkdir.status_code == 200
    file_id = mkdir.json()["id"]
    stolen = await client.get(f"/api/v1/files/{file_id}", headers={"Authorization": f"Bearer {bob}"})
    assert stolen.status_code == 404
    assert stolen.json()["error_code"] == "FILE_NOT_FOUND"


@pytest.mark.asyncio
async def test_user_can_access_own_file(client):
    token = await register_and_login(client)
    created = await client.post(
        "/api/v1/files/mkdir",
        headers={"Authorization": f"Bearer {token}"},
        json={"path": "/docs"},
    )
    listed = await client.get("/api/v1/files", params={"path": "/"}, headers={"Authorization": f"Bearer {token}"})
    assert created.json()["id"] in {row["id"] for row in listed.json()}


@pytest.mark.asyncio
async def test_non_admin_cannot_list_users(client):
    token = await register_and_login(client)
    response = await client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
