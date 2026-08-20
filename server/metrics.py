from __future__ import annotations

import time
from threading import Lock

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

REGISTRY = CollectorRegistry()

ACTIVE_CONNECTIONS = Gauge("sfos_active_connections", "Active HTTP/WS connections", registry=REGISTRY)
ACTIVE_TRANSFERS = Gauge("sfos_active_transfers", "Active file transfers", registry=REGISTRY)
UPLOAD_COUNT = Counter("sfos_uploads_total", "Completed uploads", registry=REGISTRY)
DOWNLOAD_COUNT = Counter("sfos_downloads_total", "Completed downloads", registry=REGISTRY)
BYTES_UP = Counter("sfos_bytes_uploaded_total", "Bytes uploaded", registry=REGISTRY)
BYTES_DOWN = Counter("sfos_bytes_downloaded_total", "Bytes downloaded", registry=REGISTRY)
FAILED_TRANSFERS = Counter("sfos_failed_transfers_total", "Failed transfers", registry=REGISTRY)
AUTH_FAILURES = Counter("sfos_auth_failures_total", "Authentication failures", registry=REGISTRY)
TRANSFER_DURATION = Histogram(
    "sfos_transfer_duration_seconds",
    "Transfer duration",
    registry=REGISTRY,
    buckets=(0.1, 0.5, 1, 2, 5, 10, 30, 60, 120),
)
STORAGE_BYTES = Gauge("sfos_storage_bytes", "Tracked storage usage", registry=REGISTRY)
WS_CLIENTS = Gauge("sfos_websocket_clients", "Connected websocket clients", registry=REGISTRY)


class MetricsSnapshot:
    def __init__(self) -> None:
        self._lock = Lock()
        self.uploads = 0
        self.downloads = 0
        self.bytes_up = 0
        self.bytes_down = 0
        self.failed = 0
        self.auth_failures = 0
        self.durations: list[float] = []

    def record_upload(self, size: int, duration: float) -> None:
        with self._lock:
            self.uploads += 1
            self.bytes_up += size
            self.durations.append(duration)
        UPLOAD_COUNT.inc()
        BYTES_UP.inc(size)
        TRANSFER_DURATION.observe(duration)
        ACTIVE_TRANSFERS.dec()

    def record_download(self, size: int, duration: float) -> None:
        with self._lock:
            self.downloads += 1
            self.bytes_down += size
            self.durations.append(duration)
        DOWNLOAD_COUNT.inc()
        BYTES_DOWN.inc(size)
        TRANSFER_DURATION.observe(duration)

    def record_failure(self) -> None:
        with self._lock:
            self.failed += 1
        FAILED_TRANSFERS.inc()

    def record_auth_failure(self) -> None:
        with self._lock:
            self.auth_failures += 1
        AUTH_FAILURES.inc()

    def average_duration(self) -> float:
        with self._lock:
            if not self.durations:
                return 0.0
            return sum(self.durations[-200:]) / len(self.durations[-200:])

    def as_dict(self) -> dict[str, float | int]:
        with self._lock:
            return {
                "uploads": self.uploads,
                "downloads": self.downloads,
                "bytes_uploaded": self.bytes_up,
                "bytes_downloaded": self.bytes_down,
                "failed_transfers": self.failed,
                "auth_failures": self.auth_failures,
                "average_transfer_seconds": self.average_duration(),
            }


snapshot = MetricsSnapshot()
_started = time.time()


def uptime_seconds() -> float:
    return time.time() - _started


def prometheus_bytes() -> bytes:
    return generate_latest(REGISTRY)
