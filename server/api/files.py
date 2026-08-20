from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from server.deps import current_user, file_service
from server.models import Session, User
from server.security.rate_limit import client_ip
from server.services.files import FileService
from shared.schemas import CopyRequest, FileNode, MkdirRequest, MoveRequest, RenameRequest

router = APIRouter(prefix="/files", tags=["files"])


@router.get("", response_model=list[FileNode])
async def list_files(
    path: str = "/",
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    items = await files.list_dir(user, path)
    return [FileNode.model_validate(item) for item in items]


@router.post("/mkdir", response_model=FileNode)
async def mkdir(
    body: MkdirRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.mkdir(user, body.path, client_ip(request))
    return FileNode.model_validate(item)


@router.get("/search", response_model=list[FileNode])
async def search(
    q: str | None = None,
    extension: str | None = None,
    min_size: int | None = None,
    max_size: int | None = None,
    directory: str | None = None,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    items = await files.search(
        user, q=q, extension=extension, min_size=min_size, max_size=max_size, directory=directory
    )
    return [FileNode.model_validate(item) for item in items]


@router.get("/{file_id}", response_model=FileNode)
async def get_file(
    file_id: str,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.ensure_owned(user, file_id)
    return FileNode.model_validate(item)


@router.patch("/{file_id}", response_model=FileNode)
async def rename(
    file_id: str,
    body: RenameRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.rename(user, file_id, body.name, client_ip(request))
    return FileNode.model_validate(item)


@router.post("/{file_id}/move", response_model=FileNode)
async def move(
    file_id: str,
    body: MoveRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.move(user, file_id, body.destination_dir, client_ip(request))
    return FileNode.model_validate(item)


@router.post("/{file_id}/copy", response_model=FileNode)
async def copy(
    file_id: str,
    body: CopyRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.copy(user, file_id, body.destination_dir, body.name, client_ip(request))
    return FileNode.model_validate(item)


@router.delete("/{file_id}")
async def delete(
    file_id: str,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    await files.delete(user, file_id, client_ip(request))
    return {"status": "ok"}


@router.get("/{file_id}/versions")
async def versions(
    file_id: str,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    return await files.versions_for(user, file_id)


@router.post("/{file_id}/restore")
async def restore(
    file_id: str,
    request: Request,
    version: int = Query(...),
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
):
    user, _ = pair
    item = await files.restore(user, file_id, version, client_ip(request))
    return FileNode.model_validate(item)
