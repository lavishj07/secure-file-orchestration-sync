from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Request

from server.deps import admin_service, current_user
from server.models import Session, User
from server.security.rate_limit import client_ip
from server.services.admin import AdminService
from shared.schemas import AdminConfigView, AuditView, SessionView, UserPublic

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview")
async def overview(
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    user, _ = pair
    return await admin.overview(user)


@router.get("/users", response_model=list[UserPublic])
async def users(
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    return [UserPublic.model_validate(u) for u in await admin.list_users(actor)]


@router.post("/users/{user_id}/active")
async def set_active(
    user_id: str,
    request: Request,
    active: bool = True,
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    user = await admin.set_user_active(actor, user_id, active, client_ip(request))
    return UserPublic.model_validate(user)


@router.get("/audit", response_model=list[AuditView])
async def audit(
    event: str | None = Query(default=None),
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    rows = await admin.audit_logs(actor, event)
    return [
        AuditView(
            id=row.id,
            created_at=row.created_at,
            user_id=row.user_id,
            event=row.event,
            result=row.result,
            resource=row.resource,
            ip_address=row.ip_address,
            metadata=json.loads(row.metadata_json or "{}"),
        )
        for row in rows
    ]


@router.get("/sessions", response_model=list[SessionView])
async def sessions(
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    rows = await admin.active_sessions(actor)
    return [
        SessionView(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
        )
        for row in rows
    ]


@router.get("/config", response_model=AdminConfigView)
async def get_config(
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    return await admin.get_config(actor)


@router.put("/config", response_model=AdminConfigView)
async def put_config(
    body: AdminConfigView,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    admin: AdminService = Depends(admin_service),
):
    actor, _ = pair
    return await admin.update_config(actor, body, client_ip(request))
