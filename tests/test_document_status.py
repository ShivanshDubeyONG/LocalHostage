"""A goto whose page comes back as HTTP 5xx: the finding, its evidence and the step-failure rules."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from localhostage.config import Config
from localhostage.document_status import (
    document_findings,
    document_status_finding,
    evidence_detail,
    is_document_error,
)
from localhostage.models import Severity
from localhostage.pair import RunPair
from localhostage.report import build_report
from localhostage.retest import diff_findings, finding_key
from localhostage.runner import Run, StepResult, load_run
from localhostage.step_failures import (
    CheckError,
    check_first_steps,
    check_shared_failures,
    step_failure_findings,
)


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
    assert loaded.steps[0].responded_at == "" and loaded.steps[0].request_id == ""


def test_evidence_shows_utc_time_and_request_id_only_when_known() -> None:
    step = goto(0, 500, "https://live/search")
    assert evidence_detail(step) == "document returned HTTP 500"  # older run: nothing extra
    step.responded_at = "2026-12-20T15:52:40.123Z"
    assert evidence_detail(step) == "document returned HTTP 500 at 2026-12-20 15:52:40.123 UTC"
    step.request_id = "abc-123"
    assert evidence_detail(step) == "document returned HTTP 500 at 2026-12-20 15:52:40.123 UTC, x-request-id abc-123"


def test_new_request_id_and_time_do_not_change_finding_identity() -> None:
    def finding(request_id: str, at: str) -> dict:
        live = goto(0, 500, "https://live/search?c=x")
        live.request_id, live.responded_at = request_id, at
        f = document_status_finding(pair(run(goto(0, 200, "http://local/search?c=x")), run(live)))
        assert f is not None
        return f.to_dict()

    before = finding("req-1", "2026-12-20T15:52:40.123Z")
    after = finding("req-2", "2026-12-21T09:00:00.000Z")
    assert before["evidence"] != after["evidence"]
    assert "req-1" not in before["title"] + before["summary"]
    assert finding_key(before) == finding_key(after)
    diff = diff_findings([before], [after])
    assert (len(diff["fixed"]), len(diff["still present"]), len(diff["new"])) == (0, 1, 0)
