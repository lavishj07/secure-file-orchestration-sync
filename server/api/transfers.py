from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from server.deps import current_user, file_service, transfer_service
from server.errors import AppError
from server.models import Session, User
from server.security.rate_limit import client_ip, limiter
from server.services.files import FileService
from server.services.transfers import TransferService
from shared.constants import ErrorCode
from shared.schemas import TransferView, UploadInitRequest, UploadInitResponse

router = APIRouter(tags=["transfers"])

PREVIEW_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "application/pdf",
}


@router.post("/uploads/init", response_model=UploadInitResponse)
async def upload_init(
    body: UploadInitRequest,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    limiter.check(f"upload:{client_ip(request)}", request.app.state.settings.rate_limit_upload_init)
    user, _ = pair
    return await transfers.init_upload(
        user, body.path, body.size, body.chunk_size, body.content_hash, body.mime_type
    )


@router.get("/uploads/{transfer_id}", response_model=UploadInitResponse)
async def upload_status(
    transfer_id: str,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    return await transfers.resume(user, transfer_id)


@router.put("/uploads/{transfer_id}/chunks/{index}", response_model=TransferView)
async def put_chunk(
    transfer_id: str,
    index: int,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
    x_chunk_checksum: str | None = Header(default=None),
):
    user, _ = pair
    data = await request.body()
    return await transfers.put_chunk(user, transfer_id, index, data, x_chunk_checksum)


@router.post("/uploads/{transfer_id}/complete", response_model=TransferView)
async def complete(
    transfer_id: str,
    request: Request,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    return await transfers.complete_upload(user, transfer_id, client_ip(request))


@router.post("/uploads/{transfer_id}/cancel", response_model=TransferView)
async def cancel(
    transfer_id: str,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    return await transfers.cancel(user, transfer_id)


@router.get("/transfers", response_model=list[TransferView])
async def history(
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    return await transfers.history(user)


@router.post("/downloads/init", response_model=TransferView)
async def download_init(
    request: Request,
    file_id: str = Query(...),
    version: int | None = None,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    limiter.check(f"download:{client_ip(request)}", request.app.state.settings.rate_limit_download)
    user, _ = pair
    return await transfers.init_download(user, file_id, version)


@router.get("/downloads/{transfer_id}/chunks/{index}")
async def download_chunk(
    transfer_id: str,
    index: int,
    pair: tuple[User, Session] = Depends(current_user),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    data = await transfers.download_chunk(user, transfer_id, index)
    checksum = hashlib.sha256(data).hexdigest()
    return Response(content=data, media_type="application/octet-stream", headers={"X-Chunk-Checksum": checksum})


@router.get("/files/{file_id}/preview")
async def preview(
    file_id: str,
    pair: tuple[User, Session] = Depends(current_user),
    files: FileService = Depends(file_service),
    transfers: TransferService = Depends(transfer_service),
):
    user, _ = pair
    item = await files.ensure_owned(user, file_id)
    if item.is_dir or not item.blob_id:
        raise AppError(ErrorCode.FILE_NOT_FOUND, "Nothing to preview.", 404)
    mime = item.mime_type or "application/octet-stream"
    if mime not in PREVIEW_TYPES and not mime.startswith("text/"):
        raise AppError(ErrorCode.FORBIDDEN, "Preview is not available for this type.", 403)
    if item.size > 2 * 1024 * 1024:
        raise AppError(ErrorCode.FILE_TOO_LARGE, "File is too large to preview.", 400)
    blob = await files.blobs.get(item.blob_id)
    if blob is None:
        raise AppError(ErrorCode.FILE_NOT_FOUND, "Blob is missing.", 404)
    data = files.store.open_decrypted_bytes(blob.storage_key, (item.content_hash or "").encode(), 2 * 1024 * 1024)
    return Response(content=data, media_type=mime)
