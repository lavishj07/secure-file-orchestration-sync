from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from shared.constants import SyncStatus
from shared.utils.paths import canonicalize_logical_path


class LocalIndex:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "index.json"
        self.data: dict[str, dict] = {}
        if self.path.exists():
            self.data = json.loads(self.path.read_text())

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2))

    def scan(self) -> list[dict]:
        entries = []
        for file in self.root.rglob("*"):
            if file.is_file() and file.name != "index.json":
                rel = "/" + str(file.relative_to(self.root)).replace("\\", "/")
                digest = hashlib.sha256(file.read_bytes()).hexdigest()
                entries.append(
                    {
                        "path": canonicalize_logical_path(rel),
                        "hash": digest,
                        "size": file.stat().st_size,
                        "modified_at": datetime.utcfromtimestamp(file.stat().st_mtime).isoformat(),
                    }
                )
        return entries


def classify_offline(local_hash: str | None, remote_hash: str | None) -> str:
    if remote_hash is None and local_hash:
        return SyncStatus.LOCAL_ONLY
    if local_hash is None and remote_hash:
        return SyncStatus.REMOTE_ONLY
    if local_hash == remote_hash:
        return SyncStatus.UNCHANGED
    return SyncStatus.CONFLICT
