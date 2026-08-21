from __future__ import annotations

import hashlib

import pytest

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_path_traversal_rejected(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    for path in ("/../../etc/passwd", "//etc/passwd", "/foo/../secret", "C:\\Windows"):
        response = await client.post("/api/v1/files/mkdir", headers=h, json={"path": path})
        assert response.status_code == 400
        assert response.json()["error_code"] == "PATH_INVALID"


@pytest.mark.asyncio
async def test_malicious_filename_rejected(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    response = await client.post("/api/v1/files/mkdir", headers=h, json={"path": "/ok"})
    file_id = response.json()["id"]
    bad = await client.patch(f"/api/v1/files/{file_id}", headers=h, json={"name": "../etc"})
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_oversized_file_rejected(client, settings):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    response = await client.post(
        "/api/v1/uploads/init",
        headers=h,
        json={"path": "/big.bin", "size": settings.max_file_size + 1, "chunk_size": 1024},
    )
    assert response.status_code == 400
    assert response.json()["error_code"] == "FILE_TOO_LARGE"


@pytest.mark.asyncio
async def test_corrupted_chunk_rejected(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    payload = b"abc12345"
    init = await client.post(
        "/api/v1/uploads/init",
        headers=h,
        json={
            "path": "/x.txt",
            "size": len(payload),
            "chunk_size": 1024,
            "content_hash": hashlib.sha256(payload).hexdigest(),
        },
    )
    tid = init.json()["transfer_id"]
    put = await client.put(
        f"/api/v1/uploads/{tid}/chunks/0",
        headers={**h, "X-Chunk-Checksum": "0" * 64},
        content=payload,
    )
    assert put.status_code == 400
    assert put.json()["error_code"] == "INTEGRITY_FAILURE"


@pytest.mark.asyncio
async def test_resume_skips_received_chunks(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    payload = b"resume-me-please"
    digest = hashlib.sha256(payload).hexdigest()
    init = await client.post(
        "/api/v1/uploads/init",
        headers=h,
        json={"path": "/resume.txt", "size": len(payload), "chunk_size": 1024, "content_hash": digest},
    )
    tid = init.json()["transfer_id"]
    checksum = hashlib.sha256(payload).hexdigest()
    await client.put(
        f"/api/v1/uploads/{tid}/chunks/0",
        headers={**h, "X-Chunk-Checksum": checksum},
        content=payload,
    )
    status = await client.get(f"/api/v1/uploads/{tid}", headers=h)
    assert 0 in status.json()["received_chunks"]
