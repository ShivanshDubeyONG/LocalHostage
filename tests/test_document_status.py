"""A goto whose page comes back as HTTP 5xx: recorded, reported as a finding, and the side stops."""
from __future__ import annotations

import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli
from localhostage.config import Config
from localhostage.document_status import document_findings, document_status_finding, is_document_error
from localhostage.models import Severity
from localhostage.pair import RunPair
from localhostage.report import build_report
from localhostage.runner import Run, StepResult, load_run
from localhostage.step_failures import (
    CheckError,
    check_first_steps,
    check_shared_failures,
    step_failure_findings,
)

HOME = b"<html><body><h1>home</h1></body></html>"
RESULTS = b"<html><body><h1>Stays</h1><p class='count'><strong>11</strong> stays</p></body></html>"
# the error page has the selector too, so a runner that kept going would find it and capture "oops"
ERROR = b"<html><body><h1>Server Error (500)</h1><p class='count'><strong>oops</strong></p></body></html>"


# unit tests on stored runs

def goto(index: int, status: int | None, url: str = "", value: str = "/search") -> StepResult:
    ok = status is None or status < 500
    error = "" if ok else f"HTTP {status} from {url}"
    return StepResult(index, "goto", {"value": value}, ok, error, status, url)


def run(*steps: StepResult, url: str = "http://site") -> Run:
    return Run(url=url, variant="v", steps=list(steps))


def pair(local: Run, live: Run, variant: str = "mumbai") -> RunPair:
    return RunPair(variant, local, live)


def test_is_document_error_only_for_goto_with_5xx() -> None:
    assert is_document_error(goto(0, 500, "http://x/"))
    assert is_document_error(goto(0, 503, "http://x/"))
    assert not is_document_error(goto(0, 200, "http://x/"))
    assert not is_document_error(goto(0, 404, "http://x/"))
    assert not is_document_error(goto(0, None))  # connection failure or an old run.json
    assert not is_document_error(StepResult(1, "wait_for", {"value": "h1"}, False, "Timeout", 500))


def test_local_200_live_500_is_a_high_finding_with_both_urls_and_statuses() -> None:
    p = pair(run(goto(0, 200, "http://local/search?c=x")), run(goto(0, 500, "https://live/search?c=x")))
    f = document_status_finding(p)
    assert f is not None
    assert f.check_id == "document_http_error"
    assert f.severity is Severity.HIGH
    assert f.title == "The page returned HTTP 500 on live but HTTP 200 on local"
    for text in ("'mumbai'", "step 1 (goto /search)", "HTTP 200 from http://local/search?c=x",
                 "HTTP 500 from https://live/search?c=x"):
        assert text in f.summary
    assert [(e.side, e.ref) for e in f.evidence] == [
        ("live", "https://live/search?c=x"), ("local", "http://local/search?c=x")]


def test_step_number_is_one_based_for_a_later_goto() -> None:
    local = run(goto(0, 200, "http://local/"), goto(1, 200, "http://local/search"))
    live = run(goto(0, 200, "https://live/"), goto(1, 502, "https://live/search"))
    f = document_status_finding(pair(local, live))
    assert f is not None and "step 2 (goto /search)" in f.summary


def test_500_on_both_sides_is_not_called_a_live_regression() -> None:
    p = pair(run(goto(0, 500, "http://local/search")), run(goto(0, 500, "https://live/search")))
    f = document_status_finding(p)
    assert f is not None
    assert f.check_id == "document_http_error_both"
    assert f.severity is Severity.MEDIUM
    assert "both local and live" in f.title
    assert "not a difference between local and live" in f.summary
    assert "on live but" not in f.title + f.summary
    assert {e.side for e in f.evidence} == {"local", "live"}


def test_no_finding_when_both_pages_load_or_the_other_side_never_got_there() -> None:
    assert document_status_finding(pair(run(goto(0, 200, "u")), run(goto(0, 200, "u")))) is None
    never = run(goto(0, 200, "u"), StepResult(1, "click", {"value": "#a"}, False, "Timeout"))
    live = run(goto(0, 200, "u"), StepResult(1, "click", {"value": "#a"}, True), goto(2, 500, "u"))
    assert document_status_finding(pair(never, live)) is None


def test_old_run_without_status_gives_no_document_finding() -> None:
    old = StepResult(0, "goto", {"value": "/"}, True)
    assert document_findings([pair(run(old), run(old))]) == []


def test_first_step_5xx_is_not_a_setup_error_but_connection_refused_still_is() -> None:
    p = pair(run(goto(0, 200, "http://local/")), run(goto(0, 500, "https://live/")))
    check_first_steps([p])
    refused = StepResult(0, "goto", {"value": "/"}, False, "net::ERR_CONNECTION_REFUSED at http://local/")
    with pytest.raises(CheckError, match="Could not open the local URL"):
        check_first_steps([pair(run(refused), run(goto(0, 200, "https://live/")))])


def test_both_sides_5xx_is_not_a_shared_flow_error() -> None:
    p = pair(run(goto(0, 500, "http://local/")), run(goto(0, 500, "https://live/")))
    check_shared_failures([p])  # must not raise
    wrong_selector = StepResult(1, "click", {"value": "#nope"}, False, "Timeout")
    with pytest.raises(CheckError, match="failed on both local and live"):
        check_shared_failures([pair(run(goto(0, 200, "u"), wrong_selector), run(goto(0, 200, "u"), wrong_selector))])


def test_step_failure_finding_is_not_repeated_for_a_document_error() -> None:
    p = pair(run(goto(0, 200, "http://local/")), run(goto(0, 500, "https://live/")))
    assert step_failure_findings([p]) == []


def test_summary_failed_step_is_one_based() -> None:
    failed = StepResult(2, "wait_for", {"value": "h1"}, False, "Timeout 1000ms exceeded.")
    local = run(goto(0, 200, "u"), StepResult(1, "click", {"value": "#a"}, True), failed)
    cfg = Config(local_url="http://local", live_url="https://live", flow="f.yaml")
    report = build_report(cfg, [], [pair(local, run(goto(0, 200, "u")))], datetime(2026, 1, 1))
    assert report["runs"][0]["local"]["failed_step"] == "step 3 (wait_for): Timeout 1000ms exceeded."
    assert report["runs"][0]["live"]["failed_step"] == ""


def test_old_run_json_without_status_fields_still_loads(tmp_path: Path) -> None:
    old = {
        "url": "http://localhost:3000", "variant": "a",
        "steps": [{"index": 0, "kind": "goto", "args": {"value": "/"}, "ok": True, "error": ""}],
        "captures": {}, "requests": [], "console": [], "page_errors": [], "screenshots": {},
    }
    (tmp_path / "run.json").write_text(json.dumps(old), encoding="utf-8")
    loaded = load_run(tmp_path)
    assert loaded.ok
    assert loaded.steps[0].status is None and loaded.steps[0].final_url == ""


# browser and CLI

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
    code, report_path = check(tmp_path, local, live, before)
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

    html = (report_path.parent / "report.html").read_text(encoding="utf-8")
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
