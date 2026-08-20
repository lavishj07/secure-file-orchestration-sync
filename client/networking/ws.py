from __future__ import annotations

import json
import ssl
import threading

from websockets.sync.client import connect

from shared.constants import API_PREFIX


class RealtimeClient:
    def __init__(self, base_url: str, token: str, insecure: bool = False, on_event=None) -> None:
        self.url = base_url.replace("https://", "wss://").replace("http://", "ws://")
        self.url = self.url.rstrip("/") + f"{API_PREFIX}/ws?token={token}"
        self.insecure = insecure
        self.on_event = on_event
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        ssl_ctx = None
        if self.url.startswith("wss://"):
            ssl_ctx = ssl.create_default_context()
            if self.insecure:
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl.CERT_NONE
        try:
            with connect(self.url, ssl=ssl_ctx, open_timeout=10) as ws:
                while not self._stop.is_set():
                    try:
                        raw = ws.recv(timeout=15)
                    except TimeoutError:
                        try:
                            ws.send("ping")
                        except Exception:
                            break
                        continue
                    if self.on_event:
                        try:
                            self.on_event(json.loads(raw))
                        except Exception:
                            pass
        except Exception:
            if self.on_event:
                self.on_event({"type": "DISCONNECTED", "payload": {}})
