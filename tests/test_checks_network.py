from pathlib import Path

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.checks.network import (
    check_cors_blocked,
    check_http_error_status,
    check_localhost_request,
    check_mixed_content,
    check_request_failed,
    check_slow_response,
    check_undefined_in_url,
    check_wrong_api_host,
)
from localhostage.config import Config
from localhostage.flow import Flow, Step, Variant
from localhostage.models import Severity
from localhostage.pair import run_pair
from localhostage.pair import RunPair
from localhostage.runner import Run

LIVE = "https://app.example.com"
API = "https://api.example.com"


def req(url: str, status: int | None = 200, rtype: str = "fetch", **kw) -> RequestRecord:
    return RequestRecord(method="GET", url=url, resource_type=rtype, status=status, **kw)


def pair(local: list[RequestRecord] | None = None, live: list[RequestRecord] | None = None,
         live_console: list[ConsoleRecord] | None = None, live_url: str = LIVE) -> RunPair:
    return RunPair(
        "a",
        Run(url="http://localhost:3000", variant="a", requests=local or []),
        Run(url=live_url, variant="a", requests=live or [], console=live_console or []),
    )


def config(**kw) -> Config:
    return Config(local_url="http://localhost:3000", live_url=LIVE, flow="f.yaml", **kw)


# wrong_api_host

def test_wrong_api_host_fires() -> None:
    p = pair(live=[req("http://localhost:8000/answer", status=None), req(API + "/answer")])
    findings = check_wrong_api_host(p, config(expected_api_host="api.example.com"))
    assert [f.check_id for f in findings] == ["wrong_api_host"]
    assert findings[0].evidence[0].ref == "http://localhost:8000/answer"
    assert len(findings[0].evidence) == 1


def test_wrong_api_host_quiet_on_expected_host_or_port_form() -> None:
    p = pair(live=[req(API + "/answer"), req("https://api.example.com:8443/x")])
    assert check_wrong_api_host(p, config(expected_api_host="api.example.com")) == []


def test_wrong_api_host_skips_without_config_and_ignores_same_origin_and_non_api() -> None:
    p = pair(live=[req("http://localhost:8000/x")])
    assert check_wrong_api_host(p, config()) == []
    p = pair(live=[req(LIVE + "/api/x"), req("https://cdn.other.com/a.js", rtype="script")])
    assert check_wrong_api_host(p, config(expected_api_host="api.example.com")) == []


# undefined_in_url

@pytest.mark.parametrize("path", ["/users/undefined", "/users/null/orders", "/x/[object%20Object]"])
def test_undefined_in_url_fires(path: str) -> None:
    findings = check_undefined_in_url(pair(live=[req(API + path)]), config())
    assert [f.check_id for f in findings] == ["undefined_in_url"]


def test_undefined_in_url_quiet_on_normal_and_lookalike_paths() -> None:
    p = pair(live=[req(API + "/users/42"), req(API + "/undefined-user"), req(API + "/a?id=undefined")])
    assert check_undefined_in_url(p, config()) == []


def test_undefined_in_url_ignores_local_side() -> None:
    assert check_undefined_in_url(pair(local=[req(API + "/users/undefined")]), config()) == []


# http_error_status

def test_http_error_status_fires_when_local_ok_and_live_fails() -> None:
    p = pair(local=[req("http://localhost:8000/answer")], live=[req(API + "/answer", status=500)])
    findings = check_http_error_status(p, config())
    assert [f.check_id for f in findings] == ["http_error_status"]
    assert [e.side for e in findings[0].evidence] == ["local", "live"]


def test_http_error_status_quiet_when_both_fail_or_both_ok() -> None:
    both_fail = pair(local=[req("http://l/answer", status=500)], live=[req(API + "/answer", status=500)])
    both_ok = pair(local=[req("http://l/answer")], live=[req(API + "/answer")])
    assert check_http_error_status(both_fail, config()) == []
    assert check_http_error_status(both_ok, config()) == []


def test_http_error_status_skips_none_status_and_unpaired() -> None:
    in_flight = pair(local=[req("http://l/answer")], live=[req(API + "/answer", status=None)])
    local_none = pair(local=[req("http://l/answer", status=None)], live=[req(API + "/answer", status=500)])
    unpaired = pair(local=[req("http://l/other")], live=[req(API + "/answer", status=500)])
    for p in (in_flight, local_none, unpaired):
        assert check_http_error_status(p, config()) == []


# live_requests_localhost

def test_a_localhost_request_of_a_deployed_page_fires_whether_or_not_it_was_answered() -> None:
    for status in (200, None):
        p = pair(live=[req("http://localhost:8000/api/x", status=status), req(API + "/y"), req(LIVE + "/z")])
        (f,) = check_localhost_request(p, config(live_is_remote=True))
        assert (f.check_id, f.severity) == ("live_requests_localhost", Severity.HIGH)
        assert [e.ref for e in f.evidence] == ["http://localhost:8000/api/x"] and f.evidence[0].kind == "request"
        assert f.summary.startswith("In the browser, the live page sent 1 request(s) to localhost:8000.")


def test_localhost_request_is_quiet_for_a_local_live_side_its_own_host_and_a_host_already_reported() -> None:
    p = pair(live=[req("http://localhost:8000/x")])
    assert check_localhost_request(p, config()) == []
    assert check_localhost_request(p, config(live_is_remote=True, expected_api_host="api.example.com")) == []
    own = pair(live=[req("http://127.0.0.1:9000/x")], live_url="http://127.0.0.1:9000")
    assert check_localhost_request(own, config(live_is_remote=True)) == []


# request_failed

def test_request_failed_fires() -> None:
    p = pair(live=[req(API + "/answer", status=None, failure="net::ERR_CONNECTION_REFUSED")])
    findings = check_request_failed(p, config())
    assert [f.check_id for f in findings] == ["request_failed"]
    assert "ERR_CONNECTION_REFUSED" in findings[0].evidence[0].detail


def test_request_failed_quiet_for_success_and_in_flight() -> None:
    p = pair(live=[req(API + "/a"), req(API + "/b", status=None)])  # no failure text
    assert check_request_failed(p, config()) == []


def test_request_failed_leaves_cors_blocked_request_to_cors_check() -> None:
    url = API + "/answer"
    console = [ConsoleRecord("error", f"Access to fetch at '{url}' from origin '{LIVE}' has been blocked by CORS policy: x")]
    p = pair(live=[req(url, status=None, failure="net::ERR_FAILED")], live_console=console)
    assert check_request_failed(p, config()) == []


# mixed_content

def test_mixed_content_fires_on_https_page_with_http_request() -> None:
    findings = check_mixed_content(pair(live=[req("http://api.example.com/x")]), config())
    assert [f.check_id for f in findings] == ["mixed_content"]


def test_mixed_content_quiet_on_http_page_https_request_and_loopback() -> None:
    assert check_mixed_content(pair(live=[req("http://api.example.com/x")], live_url="http://app.example.com"), config()) == []
    assert check_mixed_content(pair(live=[req(API + "/x")]), config()) == []
    assert check_mixed_content(pair(live=[req("http://localhost:8000/x")]), config()) == []


# cors_blocked (synthetic; the wording below was copied from a real Chromium run)

REAL_CORS = (
    "Access to fetch at 'http://127.0.0.1:55978/answer?q=hi' from origin 'http://127.0.0.1:55979' "
    "has been blocked by CORS policy: No 'Access-Control-Allow-Origin' header is present on the requested resource."
)


def test_cors_blocked_fires_and_attaches_the_request() -> None:
    url = "http://127.0.0.1:55978/answer?q=hi"
    p = pair(live=[req(url, status=None, failure="net::ERR_FAILED")], live_console=[ConsoleRecord("error", REAL_CORS)])
    findings = check_cors_blocked(p, config())
    assert [f.check_id for f in findings] == ["cors_blocked"]
    assert [e.kind for e in findings[0].evidence] == ["console", "request"]


def test_cors_blocked_still_fires_without_a_matching_request_record() -> None:
    findings = check_cors_blocked(pair(live_console=[ConsoleRecord("error", REAL_CORS)]), config())
    assert len(findings) == 1 and [e.kind for e in findings[0].evidence] == ["console"]


def test_cors_blocked_quiet_on_other_console_messages() -> None:
    console = [ConsoleRecord("error", "Failed to load resource: net::ERR_FAILED"),
               ConsoleRecord("log", REAL_CORS)]  # wrong type: only errors count
    assert check_cors_blocked(pair(live_console=console), config()) == []


# slow_response

def test_slow_response_fires_over_threshold() -> None:
    p = pair(live=[req(API + "/answer", duration_ms=6000.0)])
    assert [f.check_id for f in check_slow_response(p, config(slow_ms=5000))] == ["slow_response"]


def test_slow_response_quiet_under_threshold_exact_none_and_non_api() -> None:
    p = pair(live=[req(API + "/a", duration_ms=5000.0), req(API + "/b", duration_ms=None),
                   req(API + "/c.js", rtype="script", duration_ms=99999.0)])
    assert check_slow_response(p, config(slow_ms=5000)) == []


def test_severity_values_are_not_all_high() -> None:
    f = check_slow_response(pair(live=[req(API + "/a", duration_ms=9000.0)]), config(slow_ms=5000))[0]
    assert f.severity is Severity.LOW


# real browser

@pytest.mark.browser
def test_cors_blocked_against_a_real_blocked_request(tmp_path: Path) -> None:
    flow = Flow(name="cors", variants=[Variant("a", {})], steps=[Step("goto", {"value": "/"}), Step("wait_for", {"value": "#answer"})])
    with running_app("cors_missing") as app:
        cfg = Config(local_url=app.frontend, live_url=app.frontend, flow="f.yaml")
        pairs = run_pair(cfg, flow, tmp_path)
    p = pairs[0]
    findings = check_cors_blocked(p, cfg)
    assert [f.check_id for f in findings] == ["cors_blocked"]
    blocked = [r for r in p.live.requests if "/answer" in r.url]
    assert blocked and blocked[0].status is None and blocked[0].failure == "net::ERR_FAILED"
    assert check_request_failed(p, cfg) == []
