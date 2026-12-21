"""A local site whose root page misbehaves on a schedule, for the startup retry tests."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"<html><body><h1>ok</h1></body></html>"
HANG_SECONDS = 3.0  # longer than the short timeouts the tests use


@dataclass
class Hit:
    path: str
    user_agent: str


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        site: FlakySite = self.server  # type: ignore[assignment]
        path = self.path.split("?")[0]
        site.hits.append(Hit(path, self.headers.get("User-Agent", "")))
        if path != "/":
            self._send(404, b"not found")
            return
        with site.lock:
            index = site.root_hits
            site.root_hits += 1
        behaviour = site.script[index] if index < len(site.script) else site.after
        if behaviour == "hang":
            time.sleep(HANG_SECONDS)
            behaviour = "200"
        self._send(int(behaviour), PAGE)

    def _send(self, status: int, body: bytes) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # the browser gave up on a slow response


class FlakySite(ThreadingHTTPServer):
    """script[i] is what the i-th request for "/" gets: "hang" or a status code. `after` is used once it runs out."""

    daemon_threads = True

    def __init__(self, script: list[str] | None = None, after: str = "200") -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.script = script or []
        self.after = after
        self.hits = []
        self.root_hits = 0
        self.lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def start(self) -> "FlakySite":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
