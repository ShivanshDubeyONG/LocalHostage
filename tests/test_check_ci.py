"""`check --ci` run as a real subprocess: exit codes, one JSON object on stdout, and no planted secrets."""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit

import pytest

from localhostage.demo_apps.harness import running_app

FLOW = Path(__file__).parent.parent / "flows" / "example.flow.yaml"
SECRETS = ["SECRET-query-token", "SECRET-header-token", "SECRET-page-text", "SECRET-cookie-value"]
PAGE = """<html><body><h1>Home SECRET-page-text</h1>
<input id="q"><button id="go">Search</button><p id="results"></p>
<script>document.getElementById("go").onclick = () =>
  document.getElementById("results").textContent = "Results for " + document.getElementById("q").value;
</script></body></html>"""
GENERIC = "<html><body><h1>Welcome SECRET-page-text</h1></body></html>"


def make_site(redirect_search: bool = False, status: int = 200) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            if redirect_search and self.path.startswith("/search"):
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = (PAGE if self.path.startswith("/search") or not redirect_search else GENERIC).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("X-Secret", "SECRET-header-token")
            self.send_header("Set-Cookie", "session=SECRET-cookie-value")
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

    def _start(**kwargs: object) -> str:
        servers.append(make_site(**kwargs))  # type: ignore[arg-type]
        return f"http://127.0.0.1:{servers[-1].server_address[1]}"

    yield _start
    for s in servers:
        s.shutdown()
        s.server_close()


def closed_port_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


def run_ci(tmp_path: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], dict]:
    proc = subprocess.run(
        [sys.executable, "-m", "localhostage", "check", "--ci", "--out", str(tmp_path / "runs"), "--timeout", "3", *args],
        capture_output=True, text=True, timeout=180, cwd=tmp_path,
    )
    return proc, json.loads(proc.stdout)  # the whole of stdout must be one JSON object


def no_secrets(proc: subprocess.CompletedProcess[str]) -> None:
    for secret in SECRETS:
        assert secret not in proc.stdout, secret
        assert secret not in proc.stderr, secret


def write_flow_config(tmp_path: Path, local: str, live: str) -> Path:
    flow = tmp_path / "search.flow.yaml"
    flow.write_text(
        "name: search\nsteps:\n"
        "  - goto: /search?token=SECRET-query-token\n"
        "  - fill: {selector: '#q', value: rice}\n"
        "  - click: '#go'\n"
        "  - expect_text: {selector: '#results', text: Results for rice}\n",
        encoding="utf-8",
    )
    config = tmp_path / "localhostage.yaml"
    config.write_text(f"local_url: {local}\nlive_url: {live}\nflow: {flow.as_posix()}\n", encoding="utf-8")
    return config


@pytest.mark.browser
def test_quick_check_pass_exits_0(tmp_path: Path, start) -> None:
    proc, data = run_ci(tmp_path, "--local", start(), "--live", start(), "--path", "/?token=SECRET-query-token")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert data["verdict"] == "pass" and data["exit_code"] == 0 and data["findings"] == []
    no_secrets(proc)


@pytest.mark.browser
def test_quick_check_failing_finding_exits_1(tmp_path: Path, start) -> None:
    proc, data = run_ci(tmp_path, "--local", start(), "--live", start(status=500), "--path", "/?token=SECRET-query-token")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert data["verdict"] == "fail" and data["exit_code"] == 1
    assert data["findings"] and any(f["severity"] in ("high", "medium") for f in data["findings"])
    no_secrets(proc)


@pytest.mark.browser
def test_closed_port_is_blocked_and_exits_2(tmp_path: Path, start) -> None:
    proc, data = run_ci(tmp_path, "--local", start(), "--live", closed_port_url())
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert data["verdict"] == "blocked" and data["exit_code"] == 2
    no_secrets(proc)


@pytest.mark.browser
def test_saved_flow_pass_exits_0(tmp_path: Path, start) -> None:
    config = write_flow_config(tmp_path, start(), start())
    proc, data = run_ci(tmp_path, "--config", str(config))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert data["verdict"] == "pass" and data["coverage"]["kind"] == "flow"
    no_secrets(proc)


@pytest.mark.browser
def test_saved_assertion_redirected_to_generic_200_page_fails(tmp_path: Path, start) -> None:
    config = write_flow_config(tmp_path, start(), start(redirect_search=True))
    proc, data = run_ci(tmp_path, "--config", str(config))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert data["verdict"] == "fail"
    # the redirect finding is reported first; the unmet assertion is not treated as a pass either way
    assert {f["check_id"] for f in data["findings"]} & {"redirect_differs", "flow_step_failed"}
    assert data["runs"][0]["live"]["ok"] is False and data["runs"][0]["local"]["ok"] is True
    no_secrets(proc)


@pytest.mark.browser
def test_saved_assertion_failing_on_both_sides_is_incomplete(tmp_path: Path, start) -> None:
    config = write_flow_config(tmp_path, start(redirect_search=True), start(redirect_search=True))
    proc, data = run_ci(tmp_path, "--config", str(config))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert data["verdict"] == "incomplete"
    no_secrets(proc)


def test_invalid_input_exits_2_with_json_and_no_echo(tmp_path: Path) -> None:
    proc, data = run_ci(tmp_path, "--local", "http://SECRET-query-token.invalid/x?a=SECRET-header-token", "--live", "http://127.0.0.1:9")
    assert proc.returncode == 2
    assert data["verdict"] == "blocked" and data["error"] == "invalid_input"
    no_secrets(proc)


@pytest.mark.parametrize("bad", [
    ["--timeout", "SECRET-query-token"],
    ["--timeout", "-1"],
    ["--bogus", "SECRET-header-token"],
    ["SECRET-page-text"],
    ["--local"],
])
def test_bad_options_exit_2_with_one_json_object_and_no_echo(tmp_path: Path, bad: list[str]) -> None:
    proc, data = run_ci(tmp_path, *bad)
    assert proc.returncode == 2
    assert data == {"schema_version": 1, "verdict": "blocked", "error": "invalid_input", "exit_code": 2}
    assert "usage:" not in proc.stderr and "SECRET" not in proc.stderr
    no_secrets(proc)


def test_bad_options_without_ci_still_get_argparse_errors(tmp_path: Path) -> None:
    proc = subprocess.run([sys.executable, "-m", "localhostage", "check", "--timeout", "abc"],
                          capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert proc.returncode == 2 and proc.stdout == ""
    assert "usage: localhostage check" in proc.stderr and "'abc' is not a number of seconds" in proc.stderr


def test_help_with_ci_still_prints_help(tmp_path: Path) -> None:
    proc = subprocess.run([sys.executable, "-m", "localhostage", "check", "--ci", "--help"],
                          capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert proc.returncode == 0 and "--ci" in proc.stdout


def test_missing_config_exits_2_with_json(tmp_path: Path) -> None:
    proc, data = run_ci(tmp_path, "--config", str(tmp_path / "SECRET-page-text.yaml"))
    assert proc.returncode == 2 and data["error"] == "invalid_config"
    no_secrets(proc)


@pytest.mark.browser
def test_normal_output_is_unchanged_without_ci(tmp_path: Path, start) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "localhostage", "check", "--local", start(), "--live", start(), "--out", str(tmp_path / "runs"), "--timeout", "3"],
        capture_output=True, text=True, timeout=180, cwd=tmp_path,
    )
    assert proc.returncode == 0
    assert "Quick Check:" in proc.stdout and "Report written to" in proc.stdout


@pytest.mark.browser
def test_gallery_http_500_app_exits_1(tmp_path: Path) -> None:
    with running_app("good") as local, running_app("http_500") as live:
        config = tmp_path / "localhostage.yaml"
        config.write_text(
            f"local_url: {local.frontend}\nlive_url: {live.frontend}\nflow: {FLOW.as_posix()}\n"
            f"expected_api_host: {urlsplit(live.api).netloc}\n", encoding="utf-8")
        proc, data = run_ci(tmp_path, "--config", str(config))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert data["exit_code"] == 1 and "http_error_status" in [f["check_id"] for f in data["findings"]]
