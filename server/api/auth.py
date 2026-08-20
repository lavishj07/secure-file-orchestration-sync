from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from server.deps import auth_service, current_user
from server.models import Session, User
from server.security.rate_limit import client_ip, limiter
from server.services.auth import AuthService
from shared.schemas import (
    LoginRequest,
    PasswordChangeRequest,
    RegisterRequest,
    SessionView,
    TokenResponse,
    UserPublic,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic)
async def register(
    body: RegisterRequest,
    request: Request,
    auth: AuthService = Depends(auth_service),
):
    if not body.accept_terms:
        from server.errors import AppError
        from shared.constants import ErrorCode

        raise AppError(ErrorCode.VALIDATION_ERROR, "You must accept the terms.", 400)
    user = await auth.register(body.username, body.email, body.password, client_ip(request))
    return UserPublic.model_validate(user)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, auth: AuthService = Depends(auth_service)):
    settings = request.app.state.settings
    limiter.check(f"login:{client_ip(request)}:{body.username}", settings.rate_limit_login)
    token, session, user = await auth.login(
        body.username,
        body.password,
        body.remember,
        client_ip(request),
        request.headers.get("user-agent"),
    )
    return TokenResponse(
        token=token,
        expires_at=session.expires_at,
        role=user.role,
        username=user.username,
        user_id=user.id,
    )


@router.post("/logout")
async def logout(
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    auth: AuthService = Depends(auth_service),
):
    _, session = pair
    await auth.logout(session, client_ip(request))
    return {"status": "ok"}


@router.get("/me", response_model=UserPublic)
async def me(pair: tuple[User, Session] = Depends(current_user)):
    user, _ = pair
    return UserPublic.model_validate(user)


@router.post("/password")
async def change_password(
    body: PasswordChangeRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    auth: AuthService = Depends(auth_service),
):
    user, _ = pair
    await auth.change_password(user, body.current_password, body.new_password, client_ip(request))
    return {"status": "ok"}


@router.get("/sessions", response_model=list[SessionView])
async def sessions(pair: tuple[User, Session] = Depends(current_user), auth: AuthService = Depends(auth_service)):
    user, current = pair
    items = await auth.sessions.list_for_user(user.id)
    return [
        SessionView(
            id=item.id,
            created_at=item.created_at,
            last_seen_at=item.last_seen_at,
            expires_at=item.expires_at,
            ip_address=item.ip_address,
            user_agent=item.user_agent,
            current=item.id == current.id,
        )
        for item in items
    ]


@router.post("/sessions/revoke-others")
async def revoke_others(pair: tuple[User, Session] = Depends(current_user), auth: AuthService = Depends(auth_service)):
    user, current = pair
    count = await auth.sessions.revoke_others(user.id, current.id)
    return {"revoked": count}
