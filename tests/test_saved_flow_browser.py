"""A flow saved by save-flow, run in Chromium: a 200 page with the wrong result must fail the assertion."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli

pytestmark = pytest.mark.browser

SEARCH_PAGE = """<html><body>
<input id="q"><button id="go">Search</button><p id="results"></p>
<script>
  function run() {
    const q = document.getElementById("q").value;
    document.getElementById("results").textContent = %s;
  }
  document.getElementById("go").onclick = run;
  document.getElementById("q").onkeydown = (e) => { if (e.key === "Enter") run(); };
</script></body></html>"""
RIGHT = SEARCH_PAGE % '"Results for " + q'
WRONG = SEARCH_PAGE % '"No results"'


def make_site(page: str) -> ThreadingHTTPServer:
    body = page.encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def start() -> Iterator:
    servers: list[ThreadingHTTPServer] = []

    def _start(page: str) -> str:
        servers.append(make_site(page))
        return f"http://127.0.0.1:{servers[-1].server_address[1]}"

    yield _start
    for s in servers:
        s.shutdown()
        s.server_close()


def save_and_check(tmp_path: Path, local: str, live: str, submit: str = "click") -> int:
    args = ["save-flow", "--name", "search", "--local", local, "--live", live, "--path", "/search",
            "--input", "#q", "--value", "rice", "--submit", submit, "--result", "#results", "--expect", "Results for rice"]
    if submit == "click":
        args += ["--button", "#go"]
    assert cli.main(args) == 0
    return cli.main(["check", "--config", "localhostage.yaml", "--out", "runs", "--timeout", "3"])


@pytest.fixture(autouse=True)
def cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)


def report(tmp_path: Path) -> dict:
    return json.loads(sorted((tmp_path / "runs").glob("2*/report.json"))[-1].read_text(encoding="utf-8"))


def test_right_result_on_both_sides_passes(tmp_path: Path, start, capsys: pytest.CaptureFixture[str]) -> None:
    assert save_and_check(tmp_path, start(RIGHT), start(RIGHT)) == 0
    assert "No findings." in capsys.readouterr().out
    assert report(tmp_path)["verdict"] == "pass"


def test_enter_submits_the_search(tmp_path: Path, start, capsys: pytest.CaptureFixture[str]) -> None:
    assert save_and_check(tmp_path, start(RIGHT), start(RIGHT), submit="enter") == 0


def test_wrong_result_on_a_200_live_page_fails_the_assertion(tmp_path: Path, start, capsys: pytest.CaptureFixture[str]) -> None:
    assert save_and_check(tmp_path, start(RIGHT), start(WRONG)) == 1
    out = capsys.readouterr().out
    assert "[HIGH] flow_step_failed: A flow step failed on live but not on local" in out
    assert "step 4 (expect_text #results)" in out
    assert "expected #results to contain 'Results for rice', found 'No results'" in out
    data = report(tmp_path)
    assert data["runs"][0]["live"]["failed_step"].startswith("step 4 (expect_text)")
    assert data["runs"][0]["local"]["ok"] is True


def test_wrong_result_on_both_sides_is_incomplete(tmp_path: Path, start, capsys: pytest.CaptureFixture[str]) -> None:
    assert save_and_check(tmp_path, start(WRONG), start(WRONG)) == 2
    err = capsys.readouterr().err
    assert "failed on both local and live" in err and "found 'No results'" in err
    assert report(tmp_path)["verdict"] == "incomplete"
