"""Record the two runs the showcase plays back: a live-only browser crash, then the retest after the fix.

    python showcase/record.py

Both sides are the page in showcase/app, served on this machine. The live copy has an address of its own,
trail-finder.example, that only exists inside this process (.example is reserved, so it can never be a real site).
Its API first leaves out a field the page needs, then sends it. LocalHostage runs as it always does, and only the
files the result pages read are kept.
"""
from __future__ import annotations

import json
import shutil
import socket
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

from playwright.sync_api import BrowserType

from localhostage.check_cmd import run_pipeline
from localhostage.config import Config
from localhostage.flow import load_flow
from localhostage.retest import retest_once

HERE = Path(__file__).resolve().parent
APP, RECORDED = HERE / "app", HERE / "recorded"
FLOW = "trail-search.flow.yaml"
LOCAL_PORT = 5173
LIVE_HOST = "trail-finder.example"
TIMEOUT_S = 5.0
PAGE = ("index.html", "text/html")
FILES = {"/": PAGE, "/trails": PAGE, "/highlands": PAGE, "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
TRAILS = [{"name": "Glen loop", "km": 9, "tags": ["easy", "river"]},
          {"name": "Ridge path", "km": 14, "tags": ["steep", "views"]},
          {"name": "Pine wood round", "km": 6, "tags": ["easy", "shade"]}]


class AppHandler(BaseHTTPRequestHandler):
    server_version, sys_version = "trail-finder", ""

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/trails":
            sends_tags = self.server.sends_tags  # type: ignore[attr-defined]
            trails = TRAILS if sends_tags else [{k: v for k, v in t.items() if k != "tags"} for t in TRAILS]
            return self._send(200, json.dumps(trails).encode(), "application/json")
        if path in FILES:
            name, kind = FILES[path]
            return self._send(200, (APP / name).read_bytes(), kind)
        self._send(404, b"not found", "text/plain")

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def trail_app(port: int, sends_tags: bool) -> Iterator[ThreadingHTTPServer]:
    server = ThreadingHTTPServer(("127.0.0.1", port), AppHandler)
    server.daemon_threads = True
    server.sends_tags = sends_tags  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def live_name(port: int) -> Iterator[None]:
    """Lead trail-finder.example to the live copy, for the scanner (Python's lookup) and for Chromium (a launch option)."""
    lookup, launch = socket.getaddrinfo, BrowserType.launch

    def own_lookup(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host in (LIVE_HOST, LIVE_HOST.encode()):
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", port))]
        return lookup(host, *args, **kwargs)

    def own_launch(self: BrowserType, **options: Any) -> Any:
        return launch(self, args=[f"--host-resolver-rules=MAP {LIVE_HOST} 127.0.0.1:{port}"], **options)

    socket.getaddrinfo, BrowserType.launch = own_lookup, own_launch
    try:
        yield
    finally:
        socket.getaddrinfo, BrowserType.launch = lookup, launch


def keep(run_dir: Path, to: Path) -> None:
    """Copy what the result pages read, and nothing else: no replay inputs, no report.html, no runs index."""
    wanted = [run_dir / "report.json", run_dir / "retest.json", *run_dir.glob("*/*/run.json"), *run_dir.glob("*/*/*.png")]
    for file in (f for f in wanted if f.is_file()):
        target = to / run_dir.name / file.relative_to(run_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)


def record(to: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the crash and its retest into a folder outside the repo, check they are what the page says, keep the files."""
    with tempfile.TemporaryDirectory() as out, trail_app(LOCAL_PORT, True) as local, trail_app(0, False) as live, live_name(live.server_port):
        cfg = Config(local_url=f"http://localhost:{local.server_port}", live_url=f"http://{LIVE_HOST}", flow=FLOW, live_is_remote=True)
        _, crash, crash_path = run_pipeline(cfg, out, timeout_s=TIMEOUT_S, flow=load_flow(APP / FLOW))
        live.sends_tags = True  # type: ignore[attr-defined]  # the fix
        _, fixed, fixed_path, _ = retest_once(str(crash_path.parent), note=lambda _: None)
        got = (crash["verdict"], [f["check_id"] for f in crash["findings"]], fixed["verdict"], fixed["findings"])
        if got != ("fail", ["page_error_live"], "pass", []):
            raise SystemExit(f"error: the runs are not the crash and its fix, so nothing was kept: {got} {crash['problems']}")
        if to.exists():
            shutil.rmtree(to)
        for path in (crash_path, fixed_path):
            keep(path.parent, to)
    return crash, fixed


if __name__ == "__main__":
    for report in record(RECORDED):
        print(f"{report['created']}  {report['verdict']}  {[f['title'] for f in report['findings']]}")
    print(f"Kept in {RECORDED}")
