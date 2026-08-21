from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_login_upload_download_roundtrip(client: AsyncClient):
    token = await register_and_login(client)
    from tests.integration.test_files import _upload

    payload = b"e2e-bytes"
    await _upload(client, token, "/e2e.txt", payload)
    listed = await client.get(
        "/api/v1/files/search",
        params={"q": "e2e"},
        headers={"Authorization": f"Bearer {token}"},
    )
    file_id = listed.json()[0]["id"]
    init = await client.post(
        "/api/v1/downloads/init",
        params={"file_id": file_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    chunk = await client.get(
        f"/api/v1/downloads/{init.json()['id']}/chunks/0",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert chunk.content == payload
