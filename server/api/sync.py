from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from server.deps import current_user, file_service, sync_service
from server.models import Session, User
from server.services.files import FileService
from server.services.sync import SyncService
from shared.schemas import ConflictResolveRequest, SyncCompareRequest, SyncEntry

router = APIRouter(prefix="/sync", tags=["sync"])


@router.get("/manifest")
async def manifest(
    pair: tuple[User, Session] = Depends(current_user),
    sync: SyncService = Depends(sync_service),
):
    user, _ = pair
    return {"files": await sync.manifest(user)}


@router.post("/compare", response_model=list[SyncEntry])
async def compare(
    body: SyncCompareRequest,
    pair: tuple[User, Session] = Depends(current_user),
    sync: SyncService = Depends(sync_service),
):
    user, _ = pair
    return await sync.compare(user, body.entries)


@router.post("/resolve")
async def resolve(
    body: ConflictResolveRequest,
    pair: tuple[User, Session] = Depends(current_user),
    sync: SyncService = Depends(sync_service),
):
    user, _ = pair
    return await sync.resolve(user, body)


@router.get("/stats")
async def stats(
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    largest = await files.files.largest(user.id)
    return {
        "used": user.storage_used,
        "quota": files.settings.max_storage_per_user,
        "free": max(0, files.settings.max_storage_per_user - user.storage_used),
        "file_count": await files.files.count_for_user(user.id),
        "largest": [
            {"name": item.name, "size": item.size, "path": item.logical_path} for item in largest
        ],
        "types": await files.type_distribution(user),
    }
