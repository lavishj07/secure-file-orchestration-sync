from __future__ import annotations

import hashlib

import pytest

from tests.conftest import register_and_login


async def _upload(client, token: str, path: str, payload: bytes):
    digest = hashlib.sha256(payload).hexdigest()
    init = await client.post(
        "/api/v1/uploads/init",
        headers={"Authorization": f"Bearer {token}"},
        json={"path": path, "size": len(payload), "chunk_size": 1024, "content_hash": digest},
    )
    assert init.status_code == 200, init.text
    body = init.json()
    if body.get("deduplicated"):
        return body
    tid = body["transfer_id"]
    checksum = hashlib.sha256(payload).hexdigest()
    put = await client.put(
        f"/api/v1/uploads/{tid}/chunks/0",
        headers={"Authorization": f"Bearer {token}", "X-Chunk-Checksum": checksum},
        content=payload,
    )
    assert put.status_code == 200, put.text
    done = await client.post(
        f"/api/v1/uploads/{tid}/complete",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert done.status_code == 200, done.text
    return done.json()


@pytest.mark.asyncio
async def test_mkdir_list_rename_move_delete(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/api/v1/files/mkdir", headers=h, json={"path": "/a"})).status_code == 200
    listed = await client.get("/api/v1/files", params={"path": "/"}, headers=h)
    file_id = listed.json()[0]["id"]
    renamed = await client.patch(f"/api/v1/files/{file_id}", headers=h, json={"name": "b"})
    assert renamed.json()["logical_path"] == "/b"
    await client.post("/api/v1/files/mkdir", headers=h, json={"path": "/dest"})
    moved = await client.post(f"/api/v1/files/{file_id}/move", headers=h, json={"destination_dir": "/dest"})
    assert moved.json()["logical_path"] == "/dest/b"
    deleted = await client.delete(f"/api/v1/files/{file_id}", headers=h)
    assert deleted.status_code == 200


@pytest.mark.asyncio
async def test_upload_download_search(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    payload = b"hello-sfos-world"
    await _upload(client, token, "/notes/hello.txt", payload)
    found = await client.get("/api/v1/files/search", params={"q": "hello"}, headers=h)
    assert found.status_code == 200
    assert any(row["name"] == "hello.txt" for row in found.json())
    file_id = found.json()[0]["id"]
    init = await client.post("/api/v1/downloads/init", params={"file_id": file_id}, headers=h)
    assert init.status_code == 200, init.text
    chunk = await client.get(f"/api/v1/downloads/{init.json()['id']}/chunks/0", headers=h)
    assert chunk.content == payload
