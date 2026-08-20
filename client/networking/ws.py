from __future__ import annotations

import json
import random
import ssl
import threading
import time
from typing import Callable

from websockets.sync.client import connect

from shared.constants import API_PREFIX


class RealtimeClient:
    """Synchronous websocket client with automatic reconnect/backoff.

    - `on_event` is a callable receiving a dict payload for events.
    - Emits `CONNECTED`, `DISCONNECTED`, and raw events received from server.
    """

    def __init__(self, base_url: str, token: str, insecure: bool = False, on_event: Callable | None = None) -> None:
        self.url = base_url.replace("https://", "wss://").replace("http://", "ws://")
        self.url = self.url.rstrip("/") + f"{API_PREFIX}/ws?token={token}"
        self.insecure = insecure
        self.on_event = on_event
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # Reconnect/backoff configuration
        self._reconnect_base = 1.0
        self._reconnect_max = 30.0
        self._reconnect_jitter = 0.3
        self._open_timeout = 10
        self._recv_timeout = 15

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self, wait: float | None = 5.0) -> None:
        self._stop.set()
        if self._thread and wait:
            try:
                self._thread.join(timeout=wait)
            except Exception:
                pass

    def _notify(self, payload: dict) -> None:
        if not self.on_event:
            return
        try:
            self.on_event(payload)
        except Exception:
            # Swallow exceptions coming from callback to keep reconnect loop healthy
            pass

    def _run(self) -> None:
        backoff = self._reconnect_base
        while not self._stop.is_set():
            ssl_ctx = None
            if self.url.startswith("wss://"):
                ssl_ctx = ssl.create_default_context()
                if self.insecure:
                    ssl_ctx.check_hostname = False
                    ssl_ctx.verify_mode = ssl.CERT_NONE

            try:
                with connect(self.url, ssl=ssl_ctx, open_timeout=self._open_timeout) as ws:
                    backoff = self._reconnect_base
                    self._notify({"type": "CONNECTED", "payload": {}})
                    while not self._stop.is_set():
                        try:
                            raw = ws.recv(timeout=self._recv_timeout)
                        except TimeoutError:
                            try:
                                ws.send("ping")
                            except Exception:
                                break
                            continue
                        try:
                            data = json.loads(raw)
                        except Exception:
                            # If message is not JSON, send raw payload
                            data = {"type": "RAW", "payload": raw}
                        self._notify(data)
                    # normal exit of inner loop
                    try:
                        ws.close()
                    except Exception:
                        pass
            except Exception:
                self._notify({"type": "DISCONNECTED", "payload": {}})

            # Wait with exponential backoff + jitter before reconnecting
            if self._stop.wait(0):
                break
            jitter = 1 + random.uniform(-self._reconnect_jitter, self._reconnect_jitter)
            delay = min(self._reconnect_max, backoff) * jitter
            self._notify({"type": "RECONNECT_SCHEDULED", "payload": {"delay": delay}})
            if self._stop.wait(delay):
                break
            backoff = min(self._reconnect_max, backoff * 2)
