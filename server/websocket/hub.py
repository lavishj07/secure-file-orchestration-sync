from __future__ import annotations

import asyncio
from collections import defaultdict

from fastapi import WebSocket

from server.metrics import WS_CLIENTS
from shared.schemas import WSEvent


class Hub:
    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: str, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients[user_id].add(ws)
            WS_CLIENTS.set(sum(len(s) for s in self._clients.values()))

    async def disconnect(self, user_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self._clients[user_id].discard(ws)
            WS_CLIENTS.set(sum(len(s) for s in self._clients.values()))

    async def send_user(self, user_id: str, event: WSEvent) -> None:
        async with self._lock:
            sockets = list(self._clients.get(user_id, ()))
        dead: list[WebSocket] = []
        payload = event.model_dump()
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(user_id, ws)

    async def send_session_expired(self, user_id: str) -> None:
        await self.send_user(user_id, WSEvent(type="SESSION_EXPIRED", payload={}))

    def count(self) -> int:
        return sum(len(s) for s in self._clients.values())


hub = Hub()
