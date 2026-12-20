"""Page checks on stored runs: document status, redirects, static files, live-only errors, finding order."""
from __future__ import annotations

from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.checks import run_checks
from localhostage.checks.network import check_request_failed
from localhostage.checks.page import (
    check_console_error_live,
    check_document_status_differs,
    check_page_error_live,
    check_redirect_differs,
    check_resource_failed_live,
)
from localhostage.config import Config
from localhostage.models import Confidence, Finding, Severity, sort_findings
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult

CFG = Config("http://localhost:5173", "https://app.example.com", "f")


def goto(status: int, url: str, redirects: list[dict] | None = None, index: int = 0) -> StepResult:
    return StepResult(index, "goto", {"value": "/search"}, status < 500, "", status, url, redirects=redirects or [])


def run(*steps: StepResult, url: str = "http://site", **kw: object) -> Run:
    return Run(url=url, variant="default", steps=list(steps), **kw)  # type: ignore[arg-type]


def pair(local: Run, live: Run) -> RunPair:
    return RunPair("default", local, live)


def test_live_404_local_200_is_high_with_both_statuses() -> None:
    p = pair(run(goto(200, "http://localhost:5173/search")), run(goto(404, "https://app.example.com/search")))
    (f,) = check_document_status_differs(p, CFG)
    assert f.severity is Severity.HIGH
    assert "HTTP 200" in f.summary and "HTTP 404" in f.summary
    assert [(e.side, e.status, e.step_index) for e in f.evidence] == [("local", 200, 0), ("live", 404, 0)]


def test_local_404_live_200_is_medium() -> None:
    p = pair(run(goto(404, "http://l/search")), run(goto(200, "https://a/search")))
    (f,) = check_document_status_differs(p, CFG)
    assert f.severity is Severity.MEDIUM
    assert "on local only" in f.title


def test_document_status_leaves_5xx_and_matching_statuses_alone() -> None:
    assert check_document_status_differs(pair(run(goto(200, "l")), run(goto(500, "a"))), CFG) == []
    assert check_document_status_differs(pair(run(goto(404, "l")), run(goto(404, "a"))), CFG) == []
    assert check_document_status_differs(pair(run(goto(200, "l")), run(goto(201, "a"))), CFG) == []


def test_redirect_to_a_different_path_on_live_is_reported_with_the_chain() -> None:
    hop = [{"url": "https://app.example.com/search", "status": 302}]
    p = pair(run(goto(200, "http://localhost:5173/search")), run(goto(200, "https://app.example.com/login", hop)))
    (f,) = check_redirect_differs(p, CFG)
    assert f.severity is Severity.MEDIUM
    assert "/search on local and /login on live" in f.summary
    assert "https://app.example.com/search (302) -> https://app.example.com/login (200)" in f.evidence[1].detail


def test_redirect_to_the_same_path_is_not_a_difference() -> None:
    # http -> https or host-only redirects land on the same path
    hop = [{"url": "http://app.example.com/search", "status": 301}]
    p = pair(run(goto(200, "http://localhost:5173/search")), run(goto(200, "https://app.example.com/search", hop)))
    assert check_redirect_differs(p, CFG) == []


def test_no_redirect_on_either_side_is_left_to_other_checks() -> None:
    p = pair(run(goto(200, "http://l/a")), run(goto(200, "https://a/b")))
    assert check_redirect_differs(p, CFG) == []


def req(url: str, status: int | None, kind: str = "script", failure: str = "") -> RequestRecord:
    return RequestRecord("GET", url, kind, status=status, failure=failure)


def test_script_404_on_live_only_is_high() -> None:
    local = run(requests=[req("http://localhost:5173/assets/app.js", 200)])
    live = run(requests=[req("https://app.example.com/assets/app.js", 404, failure="net::ERR_ABORTED")])
    (f,) = check_resource_failed_live(pair(local, live), CFG)
    assert f.severity is Severity.HIGH
    assert "app.js (404)" in f.summary
    assert {e.side for e in f.evidence} == {"local", "live"}


def test_resource_failing_on_both_or_api_requests_are_not_static_failures() -> None:
    both = pair(run(requests=[req("http://l/x.css", 404, "stylesheet")]), run(requests=[req("https://a/x.css", 404, "stylesheet")]))
    assert check_resource_failed_live(both, CFG) == []
    api = pair(run(requests=[req("http://l/api", 200, "fetch")]), run(requests=[req("https://a/api", 500, "fetch")]))
    assert check_resource_failed_live(api, CFG) == []


def test_live_only_missing_image_is_reported() -> None:
    p = pair(run(), run(requests=[req("https://a/logo.png", 404, "image")]))
    (f,) = check_resource_failed_live(p, CFG)
    assert [e.side for e in f.evidence] == ["live"]


def test_request_failed_skips_requests_that_got_a_status() -> None:
    # Chromium aborts a 404 script after its response; that is not a network failure
    live = run(requests=[req("https://a/app.js", 404, failure="net::ERR_ABORTED"), req("https://down/x", None, "fetch", "net::ERR_NAME_NOT_RESOLVED")])
    (f,) = check_request_failed(pair(run(), live), CFG)
    assert "https://down/x" in f.summary and len(f.evidence) == 1


def test_page_error_only_on_live_ignores_origin_differences() -> None:
    local = run(page_errors=["TypeError at http://localhost:5173/app.js:1"])
    live = run(page_errors=["TypeError at https://app.example.com/app.js:1", "ReferenceError: API_URL is not defined"])
    (f,) = check_page_error_live(pair(local, live), CFG)
    assert f.severity is Severity.MEDIUM
    assert [e.detail for e in f.evidence] == ["ReferenceError: API_URL is not defined"]


def test_console_error_live_skips_resource_and_cors_messages() -> None:
    noise = [
        ConsoleRecord("error", "Failed to load resource: the server responded with a status of 404 (Not Found)"),
        ConsoleRecord("error", "Access to fetch at 'https://api/x' from origin 'https://a' has been blocked by CORS policy: no header"),
        ConsoleRecord("warning", "deprecated"),
    ]
    assert check_console_error_live(pair(run(), run(console=noise)), CFG) == []
    live = run(console=noise + [ConsoleRecord("error", "config missing")])
    (f,) = check_console_error_live(pair(run(), live), CFG)
    assert f.severity is Severity.LOW and f.evidence[0].detail == "config missing"


def finding(check_id: str, severity: Severity) -> Finding:
    return Finding(check_id, "t", severity, Confidence.LOW, "s")


def test_document_and_route_findings_lead_within_a_severity() -> None:
    ordered = sort_findings([
        finding("cors_blocked", Severity.HIGH),
        finding("resource_failed_live", Severity.HIGH),
        finding("document_http_error", Severity.HIGH),
        finding("aaa_other", Severity.MEDIUM),
        finding("document_http_error_both", Severity.MEDIUM),
        finding("redirect_differs", Severity.MEDIUM),
    ])
    assert [f.check_id for f in ordered] == [
        "document_http_error", "resource_failed_live", "cors_blocked",
        "redirect_differs", "document_http_error_both", "aaa_other",
    ]


def test_run_checks_includes_page_checks() -> None:
    p = pair(run(goto(200, "http://l/search")), run(goto(404, "https://a/search")))
    assert "document_status_differs" in [f.check_id for f in run_checks([p], None, CFG)]
