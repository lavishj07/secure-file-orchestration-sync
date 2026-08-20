"""Path sanitization shared by client and server.

Never concatenate user-controlled path fragments onto a filesystem root.
Logical paths are POSIX-style identifiers inside a user's virtual tree.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath

_UNSAFE_NAME = re.compile(r"[\x00-\x1f\\]|[\x7f]")
_RESERVED = {".", ".."}


class PathValidationError(ValueError):
    pass


def sanitize_filename(name: str, max_length: int = 255) -> str:
    if not name or not name.strip():
        raise PathValidationError("Filename is empty.")
    name = name.strip()
    if name in _RESERVED:
        raise PathValidationError("Filename is reserved.")
    if _UNSAFE_NAME.search(name):
        raise PathValidationError("Filename contains illegal characters.")
    if "/" in name or "\\" in name:
        raise PathValidationError("Filename must not contain path separators.")
    if len(name) > max_length:
        raise PathValidationError("Filename exceeds maximum length.")
    if name.startswith("-") and name.lower().endswith(".exe"):
        raise PathValidationError("Filename is not allowed.")
    return name


def canonicalize_logical_path(path: str, max_depth: int = 16) -> str:
    """Return a normalized virtual path starting with '/'."""
    if path is None:
        raise PathValidationError("Path is required.")
    raw = str(path).replace("\\", "/")
    if raw.startswith("//") or re.match(r"^[a-zA-Z]:", raw):
        raise PathValidationError("Absolute host paths are not allowed.")
    if "\x00" in raw:
        raise PathValidationError("Path contains a null byte.")
    if not raw.startswith("/"):
        raw = "/" + raw
    parts: list[str] = []
    for part in PurePosixPath(raw).parts:
        if part == "/":
            continue
        if part in _RESERVED:
            raise PathValidationError("Path traversal is not allowed.")
        if part in ("~",) or part.startswith("~"):
            raise PathValidationError("Home-relative paths are not allowed.")
        parts.append(sanitize_filename(part))
    if len(parts) > max_depth:
        raise PathValidationError("Path exceeds maximum directory depth.")
    return "/" + "/".join(parts) if parts else "/"


def parent_logical_path(path: str) -> str:
    path = canonicalize_logical_path(path)
    parent = posixpath.dirname(path)
    return parent if parent else "/"


def join_logical(parent: str, name: str) -> str:
    parent = canonicalize_logical_path(parent)
    name = sanitize_filename(name)
    if parent == "/":
        return f"/{name}"
    return f"{parent}/{name}"


def split_name(path: str) -> tuple[str, str]:
    path = canonicalize_logical_path(path)
    if path == "/":
        return "/", ""
    parent = posixpath.dirname(path) or "/"
    name = posixpath.basename(path)
    return parent, name
