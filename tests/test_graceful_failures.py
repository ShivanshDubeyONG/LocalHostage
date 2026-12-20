"""User mistakes and broken servers must give a plain `error:` line and exit 2, never a traceback."""
from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli
from localhostage.demo_apps.harness import running_app

PAGE = b"<html><body><h1 id='hello'>hello</h1></body></html>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def _send(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/slow":
            time.sleep(3)
            self._send(PAGE, "text/html")
        elif self.path == "/text":
            self._send(b"just text", "text/plain")
        elif self.path == "/json":
            self._send(b'{"a": 1}', "application/json")
        elif self.path in ("/redir", "/loop"):
            self.send_response(302)
            self.send_header("Location", "/" if self.path == "/redir" else "/loop")
            self.end_headers()
        else:
            self._send(PAGE, "text/html")


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        pass  # the browser or httpx hanging up on /slow is expected here


@pytest.fixture
def site() -> Iterator[str]:
    server = QuietServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def closed_url() -> str:
    # a port that was free a moment ago and has nothing listening
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}"


def write_flow(tmp_path: Path, steps: str) -> Path:
    path = tmp_path / "my.flow.yaml"
    path.write_text(f"name: t\nsteps:\n{steps}", encoding="utf-8")
    return path


def write_config(tmp_path: Path, local: str, live: str, flow: Path | str) -> str:
    path = tmp_path / "localhostage.yaml"
    path.write_text(f"local_url: {local}\nlive_url: {live}\nflow: {flow}\n", encoding="utf-8")
    return str(path)


def run_check(tmp_path: Path, config: str, *extra: str) -> int:
    return cli.main(["check", "--config", config, "--out", str(tmp_path / "runs"), *extra])


def assert_plain_error(captured: pytest.CaptureFixture[str], *words: str) -> str:
    out, err = captured.readouterr()
    assert err.startswith("error:"), err
    assert "Traceback" not in out + err
    for word in words:
        assert word in err, f"{word!r} not in {err!r}"
    return err


# unreachable live URL

def test_scan_unreachable_url(tmp_path: Path, closed_url: str, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, "http://localhost:1", closed_url, "f.yaml")
    assert cli.main(["scan", "--config", config, "--timeout", "3"]) == 2
    assert_plain_error(capsys, closed_url)


@pytest.mark.browser
def test_check_unreachable_live_url(tmp_path: Path, closed_url: str, capsys: pytest.CaptureFixture[str]) -> None:
    flow = write_flow(tmp_path, "  - goto: /\n")
    config = write_config(tmp_path, "http://localhost:1", closed_url, flow)
    assert run_check(tmp_path, config, "--timeout", "3") == 2
    err = assert_plain_error(capsys, closed_url, "Could not open the live URL")
    assert "Could not open the local URL" in err  # both sides are named, not just the first
    report = json.loads(next((tmp_path / "runs").glob("*/report.json")).read_text(encoding="utf-8"))
    assert report["status"] == "blocked" and report["verdict"] == "blocked"


@pytest.mark.browser
def test_check_unreachable_local_url_names_the_side(
    tmp_path: Path, site: str, closed_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = write_flow(tmp_path, "  - goto: /\n")
    config = write_config(tmp_path, closed_url, site, flow)
    assert run_check(tmp_path, config, "--timeout", "3") == 2
    assert_plain_error(capsys, "Could not open the local URL", "ERR_CONNECTION_REFUSED", "server is running")


# timeout

def test_scan_timeout_says_to_raise_timeout(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, "http://localhost:1", f"{site}/slow", "f.yaml")
    assert cli.main(["scan", "--config", config, "--timeout", "1"]) == 2
    assert_plain_error(capsys, "Timed out", "--timeout")


@pytest.mark.browser
def test_check_browser_timeout_says_to_raise_timeout(
    tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = write_flow(tmp_path, "  - goto: /slow\n")
    config = write_config(tmp_path, site, site, flow)
    assert run_check(tmp_path, config, "--timeout", "1") == 2
    assert_plain_error(capsys, "Could not open the local URL", "Timeout 1000ms", "--timeout")


@pytest.mark.parametrize("value", ["0", "-2", "abc"])
def test_timeout_option_rejects_bad_values(value: str, capsys: pytest.CaptureFixture[str]) -> None:
    for command in ("scan", "check"):
        with pytest.raises(SystemExit) as exc:
            cli.main([command, "--timeout", value])
        assert exc.value.code == 2
    assert "--timeout" in capsys.readouterr().err


def test_timeout_option_default_and_value() -> None:
    parser = cli.build_parser()
    assert parser.parse_args(["scan"]).timeout == 10.0
    assert parser.parse_args(["check", "--timeout", "2.5"]).timeout == 2.5


# non-HTML response

@pytest.mark.parametrize("path, content_type", [("/text", "text/plain"), ("/json", "application/json")])
def test_scan_non_html_response(
    path: str, content_type: str, tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write_config(tmp_path, "http://localhost:1", site + path, "f.yaml")
    assert cli.main(["scan", "--config", config]) == 2
    assert_plain_error(capsys, "did not return an HTML page", content_type, "live_url")


@pytest.mark.browser
def test_check_non_html_live_response_skips_the_scan_only(
    tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # the static scan is extra evidence: its failure is reported but the browser comparison still runs
    flow = write_flow(tmp_path, "  - goto: /\n")
    config = write_config(tmp_path, site, site + "/json", flow)
    assert run_check(tmp_path, config) == 0
    out = capsys.readouterr().out
    assert "static scan skipped" in out and "did not return an HTML page" in out
    assert "browser comparison ran" in out
    report = json.loads(next((tmp_path / "runs").glob("*/report.json")).read_text(encoding="utf-8"))
    assert report["status"] == "complete" and report["verdict"] == "pass"
    assert [c["state"] for c in report["checks"]] == ["ran", "skipped"]


# missing config or flow file

@pytest.mark.parametrize("command", ["scan", "check"])
def test_missing_config_file(command: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([command, "--config", str(tmp_path / "nope.yaml")]) == 2
    assert_plain_error(capsys, "Cannot read config file", "Check the path")


def test_missing_flow_file(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, site, site, tmp_path / "nope.flow.yaml")
    assert run_check(tmp_path, config) == 2
    assert_plain_error(capsys, "Cannot read flow file", "Check the path")


def test_broken_flow_file(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    flow = tmp_path / "bad.flow.yaml"
    flow.write_text("name: t\nsteps: []\n", encoding="utf-8")
    config = write_config(tmp_path, site, site, flow)
    assert run_check(tmp_path, config) == 2
    assert_plain_error(capsys, "'steps' must be a non-empty list")


# selector not found

@pytest.mark.browser
def test_selector_missing_on_both_sides_is_a_flow_error(
    tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]
) -> None:
    flow = write_flow(tmp_path, "  - goto: /\n  - click: '#nope'\n")
    config = write_config(tmp_path, site, site, flow)
    assert run_check(tmp_path, config, "--timeout", "1") == 2
    assert_plain_error(capsys, "step 2 (click #nope)", "failed on both local and live", "fix the selector")


@pytest.mark.browser
def test_selector_missing_on_live_only_is_a_finding(
    tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # the good app has #q; the plain fixture page does not
    flow = write_flow(tmp_path, "  - goto: /\n  - fill: {selector: '#q', value: hi}\n")
    out = tmp_path / "runs"
    with running_app("good") as local:
        config = write_config(tmp_path, local.frontend, site, flow)
        code = cli.main(["check", "--config", config, "--out", str(out), "--timeout", "1"])
    text = capsys.readouterr()
    assert code == 1
    assert "flow_step_failed" in text.out
    assert "Traceback" not in text.out + text.err
    report = json.loads(next(out.glob("*/report.json")).read_text(encoding="utf-8"))
    finding = next(f for f in report["findings"] if f["check_id"] == "flow_step_failed")
    assert finding["evidence"][0]["side"] == "live"
    assert "#q" in finding["summary"]
    assert report["verdict"] == "fail"


# redirects

@pytest.mark.browser
def test_redirect_is_followed_not_an_error(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    flow = write_flow(tmp_path, f"  - goto: {site}/redir\n  - wait_for: '#hello'\n")
    config = write_config(tmp_path, site, site + "/redir", flow)
    assert run_check(tmp_path, config, "--timeout", "5") == 0
    text = capsys.readouterr()
    assert "Report written to" in text.out
    assert "Traceback" not in text.out + text.err


def test_scan_follows_redirect(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, "http://localhost:1", site + "/redir", "f.yaml")
    assert cli.main(["scan", "--config", config]) == 0
    assert "Traceback" not in capsys.readouterr().err


def test_scan_redirect_loop(tmp_path: Path, site: str, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, "http://localhost:1", site + "/loop", "f.yaml")
    assert cli.main(["scan", "--config", config]) == 2
    assert_plain_error(capsys, "redirects in a loop", "redirect rules")
