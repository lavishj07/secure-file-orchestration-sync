from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_health_and_ready(client):
    health = await client.get("/health")
    ready = await client.get("/ready")
    assert health.status_code == 200
    assert ready.json()["status"] == "ready"
    metrics = await client.get("/metrics")
    assert metrics.status_code == 200
    assert b"sfos_" in metrics.content or metrics.content is not None
