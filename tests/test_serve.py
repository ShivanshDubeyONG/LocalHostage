import socket
import threading
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

from localhostage import cli
from localhostage.dashboard.server import DashboardServer
from localhostage.serve import make_server, run_serve
from tests.test_index import make_run


def start(out: Path):
    server = make_server(out, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_port}"


def stop(server, thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def test_serve_lists_runs_and_serves_the_standalone_report(tmp_path: Path) -> None:
    run = make_run(tmp_path, "20260101-100000", [{"severity": "high"}])
    (run / "report.html").write_text("<html>REPORT BODY</html>", encoding="utf-8")
    server, thread, base = start(tmp_path)
    try:
        home = httpx.get(f"{base}/")
        report = httpx.get(f"{base}/runs/20260101-100000/report.html")
    finally:
        stop(server, thread)
    assert home.status_code == 200
    assert "Run comparison" in home.text and "/runs/20260101-100000/overview" in home.text
    assert report.status_code == 200
    assert "REPORT BODY" in report.text


def test_server_binds_to_loopback_only(tmp_path: Path) -> None:
    server = make_server(tmp_path, 0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_port_in_use_exits_2_with_plain_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_run(tmp_path, "20260101-100000", [])
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        code = run_serve(str(tmp_path), port)
    err = capsys.readouterr().err
    assert code == 2
    assert f"Cannot use port {port}" in err and "--port" in err


def test_serve_creates_a_missing_runs_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    # a first-time user has no runs yet; the dashboard still starts so they can run a check
    def stop_at_once(self: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(DashboardServer, "serve_forever", stop_at_once)
    assert cli.main(["serve", "--out", str(tmp_path / "runs"), "--port", "0"]) == 0
    assert (tmp_path / "runs").is_dir()
    assert "Dashboard at http://127.0.0.1:" in capsys.readouterr().out


@pytest.mark.browser
def test_dashboard_opens_in_chromium_without_errors_and_links_resolve(tmp_path: Path) -> None:
    for name in ("20260101-100000", "20260102-100000"):
        make_run(tmp_path, name, [{"severity": "high", "check_id": "x", "title": "t", "summary": "s"}])
    server, thread, base = start(tmp_path)
    problems: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: problems.append(str(e)))
            hrefs: set[str] = set()
            for start_page in ("/", "/history", "/demos", "/runs/20260102-100000/overview"):
                page.goto(f"{base}{start_page}")
                hrefs |= set(page.eval_on_selector_all("a", "els => els.map(e => e.href.split('#')[0])"))
            for href in sorted(hrefs):
                if href.endswith("/summary.json"):  # a download, not a page
                    answer = page.request.get(href)
                    assert answer.status == 200 and "attachment" in answer.headers["content-disposition"], href
                    continue
                assert page.goto(href).status == 200, href
            browser.close()
    finally:
        stop(server, thread)
    assert problems == []
    assert f"{base}/runs/20260101-100000/overview" in hrefs
