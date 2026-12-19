import socket
import threading
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

from localhostage import cli
from localhostage.index_html import write_index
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


def test_serve_returns_index_and_report(tmp_path: Path) -> None:
    run = make_run(tmp_path, "20260101-100000", [{"severity": "high"}])
    (run / "report.html").write_text("<html>REPORT BODY</html>", encoding="utf-8")
    write_index(tmp_path)
    server, thread, base = start(tmp_path)
    try:
        index = httpx.get(f"{base}/")
        report = httpx.get(f"{base}/20260101-100000/report.html")
    finally:
        stop(server, thread)
    assert index.status_code == 200
    assert "LocalHostage runs" in index.text and "20260101-100000/report.html" in index.text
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


def test_serve_missing_runs_folder_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["serve", "--out", str(tmp_path / "nope")]) == 2
    assert "No runs folder" in capsys.readouterr().err


@pytest.mark.browser
def test_index_opens_in_chromium_without_errors_and_links_resolve(tmp_path: Path) -> None:
    for name in ("20260101-100000", "20260102-100000"):
        run = make_run(tmp_path, name, [{"severity": "high"}])
        (run / "report.html").write_text(f"<html><title>{name}</title><body>ok</body></html>", encoding="utf-8")
    write_index(tmp_path)
    server, thread, base = start(tmp_path)
    problems: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: problems.append(str(e)))
            page.goto(f"{base}/")
            hrefs = page.eval_on_selector_all("a", "els => els.map(e => e.href)")
            for href in hrefs:
                assert page.goto(href).status == 200
            browser.close()
    finally:
        stop(server, thread)
    assert problems == []
    assert hrefs == [f"{base}/20260102-100000/report.html", f"{base}/20260101-100000/report.html"]
