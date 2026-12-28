"""HTTP-log oracle that records requests to a local fake API."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from twicesafe.oracle import Effect


class HttpLogOracle:
    def __init__(self, marker: str, host: str = "127.0.0.1") -> None:
        self._marker = marker
        self._host = host
        self._lock = threading.Lock()
        self._requests: list[dict[str, object]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._ensure_server()

    @property
    def url(self) -> str:
        server = self._require_server()
        address = server.server_address
        host = address[0]
        port = address[1]
        if isinstance(host, bytes):
            host = host.decode("utf-8")
        return f"http://{host}:{int(port)}/effect"

    async def reset(self) -> None:
        self._ensure_server()
        with self._lock:
            self._requests.clear()

    async def effects(self) -> list[Effect]:
        with self._lock:
            snapshot = list(self._requests)
        effects: list[Effect] = []
        for index, item in enumerate(snapshot):
            body = str(item.get("body", ""))
            if self._marker not in body:
                continue
            effects.append(
                Effect(
                    key=f"http:{index}",
                    data={
                        "marker": self._marker,
                        "title": self._marker,
                        "method": item.get("method"),
                        "path": item.get("path"),
                    },
                )
            )
        return effects

    async def close(self) -> None:
        server = self._server
        thread = self._thread
        self._server = None
        self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=2.0)

    def _ensure_server(self) -> None:
        if self._server is not None:
            return
        oracle = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                with oracle._lock:
                    oracle._requests.append(
                        {
                            "method": "POST",
                            "path": self.path,
                            "body": body,
                        }
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, format: str, *args: object) -> None:
                return

        server = ThreadingHTTPServer((self._host, 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self._server = server
        self._thread = thread

    def _require_server(self) -> ThreadingHTTPServer:
        self._ensure_server()
        if self._server is None:
            raise RuntimeError("HTTP log server failed to start")
        return self._server
