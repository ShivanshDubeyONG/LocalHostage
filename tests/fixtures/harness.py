"""Start a fixture app: a frontend server and an API server on free ports."""
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator
from urllib.parse import parse_qs, urlparse

FIXTURES_DIR = Path(__file__).parent
API_PLACEHOLDER = "__API_URL__"
CONTENT_TYPES = {".html": "text/html", ".js": "application/javascript"}


@dataclass
class AppUrls:
    frontend: str
    api: str


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class StaticHandler(QuietHandler):
    def __init__(self, *args: object, root: Path, api_url: str, **kwargs: object) -> None:
        # set before super().__init__, which handles the request right away
        self.root = root
        self.api_url = api_url
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        name = urlparse(self.path).path.lstrip("/") or "index.html"
        path = self.root / name
        if not path.is_file() or path.resolve().parent != self.root.resolve():
            self.send_bytes(b"not found", "text/plain", 404)
            return
        # the API port is only known at startup, so it is filled in when served
        text = path.read_text(encoding="utf-8").replace(API_PLACEHOLDER, self.api_url)
        content_type = CONTENT_TYPES.get(path.suffix, "text/plain")
        self.send_bytes(text.encode("utf-8"), content_type + "; charset=utf-8")


class GoodApiHandler(QuietHandler):
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path != "/answer":
            self.send_bytes(b"not found", "text/plain", 404)
            return
        q = parse_qs(url.query).get("q", [""])[0]
        body = json.dumps({"q": q, "answer": "You asked: " + q}).encode("utf-8")
        self.send_response(200)
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")


class NoCorsApiHandler(GoodApiHandler):
    """Same API as good, but it never sends Access-Control-* headers."""

    def send_cors_headers(self) -> None:
        pass


class CannedApiHandler(GoodApiHandler):
    """Ignores q and always gives the same answer, like a stuck cache or a fallback mode."""

    def do_GET(self) -> None:
        if urlparse(self.path).path != "/answer":
            self.send_bytes(b"not found", "text/plain", 404)
            return
        self.send_json({"q": "", "answer": "Sorry, try again later."})


class ErrorApiHandler(GoodApiHandler):
    """Every GET fails with a 500 and a JSON error body."""

    def do_GET(self) -> None:
        self.send_json({"error": "internal error"}, 500)


class NoUserApiHandler(GoodApiHandler):
    """Only /answer exists, so /users/undefined/answer is a 404 with a JSON body."""

    def do_GET(self) -> None:
        self.send_json({"error": "no such user"}, 404)


# "baked" and "missing_script" only matter for their frontend files
API_HANDLERS = {
    "good": GoodApiHandler,
    "baked": GoodApiHandler,
    "missing_script": GoodApiHandler,
    "noisy": GoodApiHandler,
    "cors_missing": NoCorsApiHandler,
    "wrong_host": GoodApiHandler,
    "localhost_baked": GoodApiHandler,
    "undefined_url": NoUserApiHandler,
    "same_answer": CannedApiHandler,
    "http_500": ErrorApiHandler,
}
# apps that reuse another app's frontend files and only differ in their API
FRONTEND_DIRS = {"same_answer": "good", "http_500": "good"}


def _start(server: ThreadingHTTPServer) -> threading.Thread:
    # default poll_interval is 0.5s, which makes every shutdown slow
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    return thread


@contextmanager
def running_app(name: str) -> Iterator[AppUrls]:
    """Serve tests/fixtures/<name>/ and its API; both stop when the block ends."""
    # port 0 lets the OS pick a free port; read the real one from the socket
    api = ThreadingHTTPServer(("127.0.0.1", 0), API_HANDLERS[name])
    api_url = "http://127.0.0.1:%d" % api.server_address[1]
    handler = partial(StaticHandler, root=FIXTURES_DIR / FRONTEND_DIRS.get(name, name), api_url=api_url)
    frontend = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    servers = [api, frontend]
    for s in servers:
        s.daemon_threads = True
    threads = [_start(s) for s in servers]
    try:
        yield AppUrls(frontend="http://127.0.0.1:%d" % frontend.server_address[1], api=api_url)
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()
        for t in threads:
            t.join(timeout=5)
