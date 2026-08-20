from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(APIModel):
    error_code: str
    message: str
    request_id: str | None = None


class RegisterRequest(APIModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_]+$")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    accept_terms: bool = True


class LoginRequest(APIModel):
    username: str
    password: str
    remember: bool = False


class TokenResponse(APIModel):
    token: str
    expires_at: datetime
    role: str
    username: str
    user_id: str


class UserPublic(APIModel):
    id: str
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None
    storage_used: int = 0


class PasswordChangeRequest(APIModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)


class FileNode(APIModel):
    id: str
    parent_id: str | None
    name: str
    logical_path: str
    is_dir: bool
    size: int
    mime_type: str | None
    content_hash: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class MkdirRequest(APIModel):
    path: str


class RenameRequest(APIModel):
    name: str


class MoveRequest(APIModel):
    destination_dir: str


class CopyRequest(APIModel):
    destination_dir: str
    name: str | None = None


class SearchQuery(APIModel):
    q: str | None = None
    extension: str | None = None
    min_size: int | None = None
    max_size: int | None = None
    directory: str | None = None


class UploadInitRequest(APIModel):
    path: str
    size: int
    chunk_size: int
    content_hash: str | None = None
    mime_type: str | None = None


class UploadInitResponse(APIModel):
    transfer_id: str
    chunk_size: int
    total_chunks: int
    received_chunks: list[int]
    existing_file_id: str | None = None
    deduplicated: bool = False


class ChunkAck(APIModel):
    index: int
    received: bool
    checksum_ok: bool


class TransferView(APIModel):
    id: str
    direction: str
    status: str
    filename: str
    logical_path: str
    bytes_total: int
    bytes_done: int
    total_chunks: int
    received_chunks: list[int]
    error: str | None = None


class FileVersionView(APIModel):
    version: int
    size: int
    content_hash: str
    created_at: datetime
    created_by: str


class SyncEntry(APIModel):
    logical_path: str
    local_hash: str | None = None
    remote_hash: str | None = None
    local_mtime: datetime | None = None
    remote_mtime: datetime | None = None
    local_size: int | None = None
    remote_size: int | None = None
    local_version: int | None = None
    remote_version: int | None = None
    status: str


class SyncCompareRequest(APIModel):
    entries: list[dict[str, Any]]


class ConflictResolveRequest(APIModel):
    logical_path: str
    resolution: Literal["keep_local", "keep_remote", "save_both", "rename"]
    new_name: str | None = None


class WSEvent(APIModel):
    type: str
    request_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(APIModel):
    status: str
    database: str
    storage: str
    workers: str
    version: str = "1.0.0"


class SessionView(APIModel):
    id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool = False


class AuditView(APIModel):
    id: str
    created_at: datetime
    user_id: str | None
    event: str
    result: str
    resource: str | None
    ip_address: str | None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdminConfigView(APIModel):
    max_file_size: int
    max_storage_per_user: int
    max_concurrent_transfers: int
    session_timeout_minutes: int
    login_attempt_threshold: int
    rate_limit_login: int
    rate_limit_api: int
    registration_enabled: bool
