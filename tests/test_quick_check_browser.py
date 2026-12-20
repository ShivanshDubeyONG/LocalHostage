"""Quick Check end to end: real servers, real Chromium, the printed output and the written report."""
from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli

pytestmark = pytest.mark.browser

PAGE = b"<html><body><h1>ok</h1></body></html>"
WITH_SCRIPT = b"<html><body><h1>ok</h1><script src='/assets/app.js'></script></body></html>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        route = self.server.routes.get(self.path.split("?")[0], (404, b"not found"))  # type: ignore[attr-defined]
        status, body = route
        self.send_response(status)
        if status in (301, 302):
            self.send_header("Location", body.decode())
            body = b""
        self.send_header("Content-Type", "application/javascript" if self.path.endswith(".js") else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Site(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, routes: dict[str, tuple[int, bytes]]) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.routes = routes

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


@pytest.fixture
def sites() -> Iterator[tuple[Site, Site]]:
    base = {"/": (200, PAGE), "/search": (200, PAGE), "/assets/app.js": (200, b"console.log(1)")}
    local, live = Site(dict(base)), Site(dict(base))
    for s in (local, live):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield local, live
    for s in (local, live):
        s.shutdown()
        s.server_close()


def quick(tmp_path: Path, local: str, live: str, path: str = "/search", *extra: str) -> int:
    return cli.main(["check", "--local", local, "--live", live, "--path", path, "--out", str(tmp_path / "runs"), "--timeout", "5", *extra])


def latest(tmp_path: Path) -> tuple[dict, str]:
    run_dir = sorted((tmp_path / "runs").glob("2*"))[-1]
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    return report, (run_dir / "report.html").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def empty_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def test_two_working_pages_pass_and_write_no_config(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = sites
    assert quick(tmp_path, local.url, live.url) == 0
    out = capsys.readouterr().out
    assert f"Quick Check: {local.url}/search (local) vs {live.url}/search (live)" in out
    assert "No findings." in out
    assert "Checks: browser comparison ran; static scan ran" in out
    report, html = latest(tmp_path)
    assert report["status"] == "complete" and report["verdict"] == "pass"
    assert report["quick_check"] == {"path": "/search"}
    assert report["config"]["flow"] == "quick check: /search"
    assert "/search (Quick Check)" in html and "Verdict: pass" in html
    assert sorted(p.name for p in tmp_path.iterdir()) == ["runs"]  # no localhostage.yaml, no flows/


def test_local_200_live_500_leads_with_the_route_and_both_statuses(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = sites
    live.routes["/search"] = (500, b"<h1>Server Error</h1>")
    assert quick(tmp_path, local.url, live.url) == 1
    out = capsys.readouterr().out
    first = out.split("\n\n")[2]  # after the Quick Check line and the count
    assert first.startswith("[HIGH] document_http_error: The page returned HTTP 500 on live but HTTP 200 on local")
    assert f"HTTP 200 from {local.url}/search on local and HTTP 500 from {live.url}/search on live" in first
    assert "live server log" in first
    report, html = latest(tmp_path)
    assert report["findings"][0]["check_id"] == "document_http_error"
    assert "Live behaves differently from local." in html


def test_redirect_on_live_only_is_reported_with_the_chain(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = sites
    live.routes["/search"] = (302, b"/login")
    live.routes["/login"] = (200, PAGE)
    assert quick(tmp_path, local.url, live.url) == 1
    out = capsys.readouterr().out
    assert "[MEDIUM] redirect_differs" in out
    assert f"{live.url}/search (302) -> {live.url}/login (200)" in out
    report, _ = latest(tmp_path)
    live_step = json.loads((sorted((tmp_path / "runs").glob("2*"))[-1] / "default/live/run.json").read_text())["steps"][0]
    assert live_step["redirects"] == [{"url": f"{live.url}/search", "status": 302}]
    assert report["findings"][0]["check_id"] == "redirect_differs"


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_unreachable_localhost_is_blocked_with_evidence_saved(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    _, live = sites
    dead = f"http://127.0.0.1:{closed_port()}"
    assert quick(tmp_path, dead, live.url) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith(f"error: Could not open the local URL {dead}")
    assert "ERR_CONNECTION_REFUSED" in captured.err and "server is running" in captured.err
    assert "Comparison blocked" in captured.out
    assert "browser comparison blocked" in captured.out
    report, html = latest(tmp_path)
    assert report["status"] == "blocked" and report["verdict"] == "blocked"
    assert report["runs"][0]["live"]["ok"] is True  # the live side's evidence is kept
    assert "Comparison blocked: one side could not be opened." in html
    assert "Verdict: pass" not in html and "Verdict: blocked" in html
    assert "Why this run is blocked" in html


def test_failed_static_scan_still_gives_browser_evidence(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    # the live page links a script that is missing: the scan cannot fetch it, the browser shows the 404
    local, live = sites
    local.routes["/search"] = live.routes["/search"] = (200, WITH_SCRIPT)
    del live.routes["/assets/app.js"]
    assert quick(tmp_path, local.url, live.url) == 1
    out = capsys.readouterr().out
    assert "[HIGH] resource_failed_live" in out
    assert f"{live.url}/assets/app.js (404)" in out
    assert "request_failed" not in out  # the 404 got an answer; it is not a network failure
    assert "static scan skipped" in out
    report, html = latest(tmp_path)
    assert [c["state"] for c in report["checks"]] == ["ran", "skipped"]
    assert "skipped" in html


def test_retest_replays_quick_check_without_yaml(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = sites
    live.routes["/search"] = (500, b"boom")
    assert quick(tmp_path, local.url, live.url, "/search", "--timeout", "4") == 1
    first_dir = sorted((tmp_path / "runs").glob("2*"))[-1]
    replay = json.loads((first_dir / "replay.json").read_text(encoding="utf-8"))
    assert replay["timeout_s"] == 4.0
    assert replay["flow"]["steps"] == [{"goto": "/search"}]
    live.routes["/search"] = (200, PAGE)  # the "fix" is deployed
    capsys.readouterr()
    assert cli.main(["retest", str(first_dir)]) == 0
    out = capsys.readouterr().out
    assert "Fixed (1):" in out and "document_http_error" in out
    report, html = latest(tmp_path)
    assert report["quick_check"] == {"path": "/search"}
    assert report["config"]["local_url"] == local.url and report["config"]["live_url"] == live.url
    assert not (tmp_path / "localhostage.yaml").exists()


def test_existing_config_is_named_as_ignored(
    tmp_path: Path, sites: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "localhostage.yaml").write_text("local_url: http://nope\n", encoding="utf-8")
    local, live = sites
    assert quick(tmp_path, local.url, live.url) == 0
    assert "localhostage.yaml is here but not used" in capsys.readouterr().err
