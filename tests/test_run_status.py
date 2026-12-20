"""Blocked, incomplete and complete runs, the verdict and exit code they give, and the checks list."""
from __future__ import annotations

from localhostage.check_cmd import exit_code
from localhostage.models import Confidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.retest import unverified_when_incomplete
from localhostage.run_status import check_list, format_checks, run_status, verdict
from localhostage.runner import Run, StepResult


def ok_goto() -> StepResult:
    return StepResult(0, "goto", {"value": "/"}, True, "", 200, "http://x/")


def refused(url: str) -> Run:
    step = StepResult(0, "goto", {"value": "/"}, False, "net::ERR_CONNECTION_REFUSED at " + url)
    return Run(url=url, variant="v", steps=[step])


def good(url: str = "http://x") -> Run:
    return Run(url=url, variant="v", steps=[ok_goto()])


def click_fails(url: str) -> Run:
    return Run(url=url, variant="v", steps=[ok_goto(), StepResult(1, "click", {"value": "#nope"}, False, "Timeout 1000ms exceeded")])


def test_both_sides_loading_is_complete() -> None:
    status = run_status([RunPair("a", good(), good())])
    assert status.state == "complete" and status.problems == [] and len(status.compared) == 1


def test_unreachable_local_blocks_and_names_the_side() -> None:
    status = run_status([RunPair("a", refused("http://localhost:5173"), good("https://live"))])
    assert status.state == "blocked"
    assert status.compared == []
    assert status.problems[0].startswith("Could not open the local URL http://localhost:5173")


def test_both_unreachable_names_both_sides_once_across_variants() -> None:
    timeout = Run(url="http://r", variant="v", steps=[StepResult(0, "goto", {"value": "/"}, False, "Page.goto: Timeout 5000ms exceeded.")])
    pairs = [RunPair("a", refused("http://l"), timeout), RunPair("b", refused("http://l"), refused("http://r"))]
    status = run_status(pairs)
    assert status.state == "blocked"
    assert len(status.problems) == 2  # one per side, even when the second variant's error text differs
    assert "local URL http://l" in status.problems[0]
    assert status.problems[1] == (
        "Could not open the live URL http://r: Page.goto: Timeout 5000ms exceeded. "
        "Check that the server is running and the URL is right, or raise --timeout."
    )


def test_one_blocked_variant_out_of_two_is_incomplete() -> None:
    status = run_status([RunPair("a", good(), good()), RunPair("b", refused("http://l"), good())])
    assert status.state == "incomplete" and [p.variant for p in status.compared] == ["a"]


def test_step_failing_on_both_sides_is_incomplete_but_still_compared() -> None:
    status = run_status([RunPair("a", click_fails("http://l"), click_fails("http://r"))])
    assert status.state == "incomplete"
    assert "step 2 (click #nope) failed on both local and live" in status.problems[0]
    assert len(status.compared) == 1


def high() -> Finding:
    return Finding("x", "t", Severity.HIGH, Confidence.HIGH, "s")


def test_verdict_and_exit_code_never_pass_an_unfinished_run() -> None:
    assert verdict("complete", []) == "pass"
    assert verdict("complete", [high()]) == "fail"
    assert verdict("blocked", []) == "blocked"
    assert verdict("incomplete", [high()]) == "incomplete"
    assert exit_code({"status": "complete"}, []) == 0
    assert exit_code({"status": "complete"}, [high()]) == 1
    assert exit_code({"status": "blocked"}, []) == 2
    assert exit_code({"status": "incomplete"}, [high()]) == 2
    assert exit_code({}, []) == 0  # reports from before status was stored


def test_check_list_marks_a_failed_scan_as_skipped() -> None:
    checks = check_list("complete", "https://a/", "timed out")
    assert checks == [
        {"name": "browser comparison", "state": "ran", "detail": "Opened the flow in Chromium on both sides."},
        {"name": "static scan", "state": "skipped", "detail": "timed out"},
    ]
    assert format_checks(checks) == "Checks: browser comparison ran; static scan skipped (timed out)"
    assert check_list("blocked", "https://a/", None)[0]["state"] == "blocked"


def test_retest_does_not_call_findings_fixed_when_the_new_run_is_blocked() -> None:
    diff = {"fixed": [{"check_id": "cors_blocked"}], "not verified": [], "still present": [], "new": []}
    report = {"status": "blocked", "problems": ["Could not open the live URL https://a: refused."]}
    out = unverified_when_incomplete(diff, report)
    assert out["fixed"] == []
    assert out["not verified"][0]["reason"].startswith("this retest was blocked: Could not open the live URL")
    assert unverified_when_incomplete(diff, {"status": "complete"}) == diff
