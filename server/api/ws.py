from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from server.security.passwords import hash_token
from server.security.rate_limit import limiter
from server.websocket.hub import hub

router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    token = ws.query_params.get("token")
    if not token:
        await ws.close(code=4401)
        return
    ip = ws.client.host if ws.client else "unknown"
    try:
        limiter.check(f"ws:{ip}", ws.app.state.settings.rate_limit_ws, 60)
    except Exception:
        await ws.close(code=4408)
        return
    factory = ws.app.state.session_factory
    session = factory()
    try:
        from sqlalchemy import select

        from server.models import Session, User

        result = await session.execute(select(Session).where(Session.token_hash == hash_token(token)))
        sess = result.scalar_one_or_none()
        if sess is None or sess.revoked:
            await ws.close(code=4401)
            return
        user = await session.get(User, sess.user_id)
        if user is None or not user.is_active:
            await ws.close(code=4401)
            return
        user_id = user.id
    finally:
        await session.close()

    await hub.connect(user_id, ws)
    try:
        while True:
            message = await ws.receive_text()
            if message == "ping":
                await ws.send_json({"type": "PONG", "payload": {}})
    except WebSocketDisconnect:
        await hub.disconnect(user_id, ws)
    except Exception:
        await hub.disconnect(user_id, ws)
