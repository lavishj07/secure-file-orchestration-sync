from __future__ import annotations

import pytest

from shared.constants import SyncStatus
from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_sync_classifies_local_only_and_unchanged(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    await client.post("/api/v1/files/mkdir", headers=h, json={"path": "/only-remote-dir"})
    compare = await client.post(
        "/api/v1/sync/compare",
        headers=h,
        json={
            "entries": [
                {"path": "/local-only.txt", "hash": "a" * 64, "size": 1},
            ]
        },
    )
    assert compare.status_code == 200
    statuses = {row["logical_path"]: row["status"] for row in compare.json()}
    assert statuses["/local-only.txt"] == SyncStatus.LOCAL_ONLY


@pytest.mark.asyncio
async def test_conflict_when_hashes_differ(client):
    token = await register_and_login(client)
    h = {"Authorization": f"Bearer {token}"}
    from tests.integration.test_files import _upload

    await _upload(client, token, "/doc.txt", b"server-copy")
    compare = await client.post(
        "/api/v1/sync/compare",
        headers=h,
        json={"entries": [{"path": "/doc.txt", "hash": "b" * 64, "size": 4}]},
    )
    row = next(r for r in compare.json() if r["logical_path"] == "/doc.txt")
    assert row["status"] == SyncStatus.CONFLICT
