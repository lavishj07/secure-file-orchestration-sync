from __future__ import annotations

import hashlib
import json
import math
import ssl
from pathlib import Path
from typing import Any

import httpx

from shared.constants import API_PREFIX
from shared.utils.paths import canonicalize_logical_path


class APIError(RuntimeError):
    def __init__(self, status: int, error_code: str, message: str, request_id: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.message = message
        self.request_id = request_id


class SFOSClient:
    def __init__(self, base_url: str, ca_cert: str | None = None, insecure: bool = False) -> None:
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None
        verify: bool | str = True
        if insecure:
            verify = False
        elif ca_cert:
            verify = ca_cert
        self._client = httpx.Client(base_url=self.base_url, verify=verify, timeout=60.0)

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        headers = {"X-Request-ID": __import__("uuid").uuid4().hex}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = self._headers()
        headers.update(kwargs.pop("headers", {}) or {})
        response = self._client.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            try:
                body = response.json()
            except Exception:
                body = {"error_code": "INTERNAL_ERROR", "message": response.text[:200]}
            raise APIError(
                response.status_code,
                str(body.get("error_code", "INTERNAL_ERROR")),
                str(body.get("message", "Request failed.")),
                body.get("request_id"),
            )
        if response.headers.get("content-type", "").startswith("application/json"):
            return response.json()
        return response.content

    def login(self, username: str, password: str, remember: bool = False) -> dict:
        data = self.request(
            "POST",
            f"{API_PREFIX}/auth/login",
            json={"username": username, "password": password, "remember": remember},
        )
        self.token = data["token"]
        return data

    def register(self, username: str, email: str, password: str) -> dict:
        return self.request(
            "POST",
            f"{API_PREFIX}/auth/register",
            json={
                "username": username,
                "email": email,
                "password": password,
                "accept_terms": True,
            },
        )

    def me(self) -> dict:
        return self.request("GET", f"{API_PREFIX}/auth/me")

    def logout(self) -> None:
        if self.token:
            try:
                self.request("POST", f"{API_PREFIX}/auth/logout")
            finally:
                self.token = None

    def list_files(self, path: str = "/") -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/files", params={"path": path})

    def mkdir(self, path: str) -> dict:
        return self.request("POST", f"{API_PREFIX}/files/mkdir", json={"path": canonicalize_logical_path(path)})

    def rename(self, file_id: str, name: str) -> dict:
        return self.request("PATCH", f"{API_PREFIX}/files/{file_id}", json={"name": name})

    def move(self, file_id: str, dest: str) -> dict:
        return self.request("POST", f"{API_PREFIX}/files/{file_id}/move", json={"destination_dir": dest})

    def copy(self, file_id: str, dest: str, name: str | None = None) -> dict:
        return self.request(
            "POST", f"{API_PREFIX}/files/{file_id}/copy", json={"destination_dir": dest, "name": name}
        )

    def delete(self, file_id: str) -> None:
        self.request("DELETE", f"{API_PREFIX}/files/{file_id}")

    def search(self, **params: Any) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/files/search", params={k: v for k, v in params.items() if v})

    def versions(self, file_id: str) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/files/{file_id}/versions")

    def restore(self, file_id: str, version: int) -> dict:
        return self.request("POST", f"{API_PREFIX}/files/{file_id}/restore", params={"version": version})

    def stats(self) -> dict:
        return self.request("GET", f"{API_PREFIX}/sync/stats")

    def transfers(self) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/transfers")

    def health(self) -> dict:
        return self.request("GET", "/health")

    def upload_file(self, local_path: Path, remote_path: str, progress=None) -> dict:
        data = local_path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        chunk_size = 1024 * 1024
        init = self.request(
            "POST",
            f"{API_PREFIX}/uploads/init",
            json={
                "path": canonicalize_logical_path(remote_path),
                "size": len(data),
                "chunk_size": chunk_size,
                "content_hash": digest,
                "mime_type": None,
            },
        )
        if init.get("deduplicated"):
            if progress:
                progress(100, len(data), len(data))
            return init
        transfer_id = init["transfer_id"]
        total = init["total_chunks"] or max(1, math.ceil(len(data) / chunk_size))
        received = set(init.get("received_chunks") or [])
        for index in range(total):
            if index in received:
                continue
            start = index * chunk_size
            chunk = data[start : start + chunk_size]
            checksum = hashlib.sha256(chunk).hexdigest()
            self.request(
                "PUT",
                f"{API_PREFIX}/uploads/{transfer_id}/chunks/{index}",
                content=chunk,
                headers={"X-Chunk-Checksum": checksum, "Content-Type": "application/octet-stream"},
            )
            if progress:
                progress(int(((index + 1) / total) * 100), min(len(data), (index + 1) * chunk_size), len(data))
        return self.request("POST", f"{API_PREFIX}/uploads/{transfer_id}/complete")

    def download_file(self, file_id: str, dest: Path, version: int | None = None, progress=None) -> Path:
        params = {"file_id": file_id}
        if version is not None:
            params["version"] = version
        init = self.request("POST", f"{API_PREFIX}/downloads/init", params=params)
        transfer_id = init["id"]
        total = init["total_chunks"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as handle:
            for index in range(total):
                chunk = self.request("GET", f"{API_PREFIX}/downloads/{transfer_id}/chunks/{index}")
                handle.write(chunk)
                if progress:
                    progress(int(((index + 1) / total) * 100), dest.stat().st_size, init["bytes_total"])
        return dest

    def preview(self, file_id: str) -> tuple[bytes, str]:
        headers = self._headers()
        response = self._client.get(f"{API_PREFIX}/files/{file_id}/preview", headers=headers)
        if response.status_code >= 400:
            raise APIError(response.status_code, "PREVIEW", "Preview failed.")
        return response.content, response.headers.get("content-type", "application/octet-stream")

    def compare_sync(self, entries: list[dict]) -> list[dict]:
        return self.request("POST", f"{API_PREFIX}/sync/compare", json={"entries": entries})

    def resolve_conflict(self, path: str, resolution: str, new_name: str | None = None) -> dict:
        return self.request(
            "POST",
            f"{API_PREFIX}/sync/resolve",
            json={"logical_path": path, "resolution": resolution, "new_name": new_name},
        )

    def sessions(self) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/auth/sessions")

    def revoke_others(self) -> dict:
        return self.request("POST", f"{API_PREFIX}/auth/sessions/revoke-others")

    def change_password(self, current: str, new: str) -> dict:
        return self.request(
            "POST", f"{API_PREFIX}/auth/password", json={"current_password": current, "new_password": new}
        )

    def admin_overview(self) -> dict:
        return self.request("GET", f"{API_PREFIX}/admin/overview")

    def admin_users(self) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/admin/users")

    def admin_set_active(self, user_id: str, active: bool) -> dict:
        return self.request("POST", f"{API_PREFIX}/admin/users/{user_id}/active", params={"active": active})

    def admin_audit(self) -> list[dict]:
        return self.request("GET", f"{API_PREFIX}/admin/audit")

    def admin_config(self) -> dict:
        return self.request("GET", f"{API_PREFIX}/admin/config")

    def admin_save_config(self, body: dict) -> dict:
        return self.request("PUT", f"{API_PREFIX}/admin/config", json=body)
