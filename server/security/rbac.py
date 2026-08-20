from __future__ import annotations

from server.errors import AppError
from shared.constants import ErrorCode, Role
from shared.utils.paths import PathValidationError, canonicalize_logical_path, sanitize_filename


def require_role(user_role: str, *allowed: str) -> None:
    if user_role not in allowed:
        raise AppError(ErrorCode.FORBIDDEN, "Insufficient permissions.", 403)


def is_admin(role: str) -> bool:
    return role == Role.ADMIN


def safe_logical_path(path: str, max_depth: int = 16) -> str:
    try:
        return canonicalize_logical_path(path, max_depth=max_depth)
    except PathValidationError as exc:
        raise AppError(ErrorCode.PATH_INVALID, str(exc), 400) from exc


def safe_name(name: str, max_length: int = 255) -> str:
    try:
        return sanitize_filename(name, max_length=max_length)
    except PathValidationError as exc:
        raise AppError(ErrorCode.PATH_INVALID, str(exc), 400) from exc
