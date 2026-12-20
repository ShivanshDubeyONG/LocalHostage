"""Browser and CLI runs of a goto whose page comes back as HTTP 5xx, against two local servers."""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli
from localhostage.runner import load_run

HOME = b"<html><body><h1>home</h1></body></html>"
RESULTS = b"<html><body><h1>Stays</h1><p class='count'><strong>11</strong> stays</p></body></html>"
# the error page has the selector too, so a runner that kept going would find it and capture "oops"
ERROR = b"<html><body><h1>Server Error (500)</h1><p class='count'><strong>oops</strong></p></body></html>"
MUMBAI_REQUEST_ID = "req-7f3a-mumbai-500"
UTC_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def make_handler(search_status: int) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            if self.path.startswith("/search"):
                status, body = (200, RESULTS) if search_status == 200 else (search_status, ERROR)
            else:
                status, body = 200, HOME
            self.send_response(status)
            if status >= 500 and "city=Mumbai" in self.path:
                self.send_header("X-Request-Id", MUMBAI_REQUEST_ID)  # Jaipur's error has none
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True


@pytest.fixture
def serve() -> Iterator:
    servers: list[QuietServer] = []

    def start(search_status: int) -> str:
        server = QuietServer(("127.0.0.1", 0), make_handler(search_status))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


SEARCH_FLOW = (
    "name: search\nsteps:\n{before}"
    "  - goto: \"/search?city=${{city}}\"\n"
    "  - wait_for: \".count strong\"\n"
    "  - capture: {{name: count, selector: \".count strong\"}}\n"
    "variants:\n  - {{name: mumbai, values: {{city: Mumbai}}}}\n  - {{name: jaipur, values: {{city: Jaipur}}}}\n"
)


def check(tmp_path: Path, local: str, live: str, before: str = "") -> tuple[int, Path]:
    flow = tmp_path / "search.flow.yaml"
    flow.write_text(SEARCH_FLOW.format(before=before), encoding="utf-8")
    config = tmp_path / "localhostage.yaml"
    config.write_text(f"local_url: {local}\nlive_url: {live}\nflow: {flow}\n", encoding="utf-8")
    out = tmp_path / "runs"
    code = cli.main(["check", "--config", str(config), "--out", str(out), "--timeout", "5"])
    return code, next(out.glob("*/report.json"))


@pytest.mark.browser
@pytest.mark.parametrize("before, step", [("", 1), ("  - goto: /\n", 2)])
def test_search_500_on_live_only_is_a_document_finding(
    before: str, step: int, tmp_path: Path, serve, capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = serve(200), serve(500)
    started = datetime.now(timezone.utc)
    code, report_path = check(tmp_path, local, live, before)
    ended = datetime.now(timezone.utc)
    out = capsys.readouterr().out
    assert code == 1
    assert "document_http_error" in out

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["verdict"] == "fail"
    assert [f["check_id"] for f in report["findings"]] == ["document_http_error", "document_http_error"]
    for f, city in zip(sorted(report["findings"], key=lambda f: "jaipur" in f["summary"]), ["Mumbai", "Jaipur"]):
        assert f["severity"] == "high"
        assert f["title"] == "The page returned HTTP 500 on live but HTTP 200 on local"
        assert f"step {step} (goto /search?city={city})" in f["summary"]
        assert f"HTTP 200 from {local}/search?city={city} on local" in f["summary"]
        assert f"HTTP 500 from {live}/search?city={city} on live" in f["summary"]

    for variant, city in (("mumbai", "Mumbai"), ("jaipur", "Jaipur")):
        live_run = load_run(report_path.parent / variant / "live")
        last = live_run.steps[-1]
        # the live side stopped at the goto: the wait_for after it was never tried
        assert len(live_run.steps) == step
        assert (last.kind, last.ok, last.status) == ("goto", False, 500)
        assert last.final_url == f"{live}/search?city={city}"
        assert live_run.captures == {}
        local_run = load_run(report_path.parent / variant / "local")
        assert local_run.ok and local_run.captures == {"count": "11"}
        assert local_run.steps[step - 1].status == 200
        summary = next(r for r in report["runs"] if r["variant"] == variant)["live"]
        assert summary["failed_step"] == f"step {step} (goto): HTTP 500 from {live}/search?city={city}"

        # when the error response arrived, in UTC, inside the time the check ran
        assert UTC_STAMP.match(last.responded_at), last.responded_at
        at = datetime.fromisoformat(last.responded_at.replace("Z", "+00:00"))
        assert started - timedelta(seconds=1) <= at <= ended + timedelta(seconds=1)
        assert last.request_id == (MUMBAI_REQUEST_ID if city == "Mumbai" else "")
        assert local_run.steps[step - 1].request_id == ""

        finding = next(f for f in report["findings"] if f"'{variant}'" in f["summary"])
        live_evidence = next(e for e in finding["evidence"] if e["side"] == "live")
        shown = last.responded_at.replace("T", " ").removesuffix("Z")
        expected = f"document returned HTTP 500 at {shown} UTC"
        if city == "Mumbai":
            expected += f", x-request-id {MUMBAI_REQUEST_ID}"
        assert live_evidence["detail"] == expected
        assert live_evidence["ref"] == f"{live}/search?city={city}"
        assert MUMBAI_REQUEST_ID not in finding["title"] + finding["summary"]

    html = (report_path.parent / "report.html").read_text(encoding="utf-8")
    mumbai_at = load_run(report_path.parent / "mumbai" / "live").steps[-1].responded_at
    jaipur_at = load_run(report_path.parent / "jaipur" / "live").steps[-1].responded_at
    assert (f"at {mumbai_at.replace('T', ' ').removesuffix('Z')} UTC, x-request-id {MUMBAI_REQUEST_ID}") in html
    assert f"at {jaipur_at.replace('T', ' ').removesuffix('Z')} UTC</span>" in html  # no request id after it
    assert html.count("x-request-id") == 1
    assert "The page returned HTTP 500 on live but HTTP 200 on local" in html
    assert f"HTTP 500 from {live}/search?city=Mumbai on live" in html
    assert f"no: step {step} (goto): HTTP 500 from {live}/search?city=Jaipur" in html
    assert "output_differs_from_local" not in html and "flow_step_failed" not in html


@pytest.mark.browser
def test_search_200_on_both_sides_is_clean(tmp_path: Path, serve, capsys: pytest.CaptureFixture[str]) -> None:
    local, live = serve(200), serve(200)
    code, report_path = check(tmp_path, local, live)
    assert code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["verdict"] == "pass"
    assert not [f for f in report["findings"] if f["check_id"].startswith("document_http_error")]
    live_run = load_run(report_path.parent / "mumbai" / "live")
    assert live_run.ok and live_run.captures == {"count": "11"}
    assert (live_run.steps[0].status, live_run.steps[0].final_url) == (200, f"{live}/search?city=Mumbai")
    assert UTC_STAMP.match(live_run.steps[0].responded_at) and live_run.steps[0].request_id == ""
    assert (report_path.parent / "report.html").exists()


@pytest.mark.browser
def test_search_500_on_both_sides_is_reported_not_as_live_only(
    tmp_path: Path, serve, capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = serve(500), serve(500)
    code, report_path = check(tmp_path, local, live)
    assert code == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert [f["check_id"] for f in report["findings"]] == ["document_http_error_both"] * 2
    assert all("on live but" not in f["title"] + f["summary"] for f in report["findings"])
    assert (report_path.parent / "report.html").exists()
