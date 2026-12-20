"""Retest of document HTTP findings: fixed only when the rerun shows the same navigation loading."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from localhostage.document_status import document_status_finding
from localhostage.pair import RunPair, run_dir
from localhostage.recovery import NOT_VERIFIED, document_identity, verify_fixed
from localhostage.report_html import render_report
from localhostage.retest import _refs_key, diff_findings, finding_key, format_diff
from localhostage.runner import Run, StepResult, save_run
from tests.test_report_html import make_report

LOCAL = "http://127.0.0.1:3000/search?city=Mumbai"
LIVE = "https://app.example.com/search?city=Mumbai"


def goto(index: int, status: int | None, url: str, request_id: str = "") -> StepResult:
    ok = status is not None and status < 500
    error = "" if ok else (f"HTTP {status} from {url}" if status else "net::ERR_CONNECTION_REFUSED")
    return StepResult(index, "goto", {"value": "/search"}, ok, error, status, url, "", request_id)


def run(variant: str, *steps: StepResult) -> Run:
    return Run(url="http://x", variant=variant, steps=list(steps))


def old_finding(variant: str = "mumbai", index: int = 0, local: str = LOCAL, live: str = LIVE,
                request_id: str = "req-old") -> dict[str, Any]:
    before = [goto(i, 200, "http://x/") for i in range(index)]
    p = RunPair(variant, run(variant, *before, goto(index, 200, local)),
                run(variant, *before, goto(index, 500, live, request_id)))
    f = document_status_finding(p)
    assert f is not None
    return f.to_dict()


def write_new_run(root: Path, variant: str, local: list[StepResult], live: list[StepResult]) -> None:
    for side, steps in (("local", local), ("live", live)):
        folder = run_dir(root, variant, side)
        folder.mkdir(parents=True)
        save_run(run(variant, *steps), folder)


def retest(root: Path, before: list[dict], after: list[dict], replayed: bool = True) -> dict[str, list[dict]]:
    return verify_fixed(diff_findings(before, after), root, replayed)


def counts(diff: dict[str, list[dict]]) -> tuple[int, int, int, int]:
    return tuple(len(diff[g]) for g in ("fixed", NOT_VERIFIED, "still present", "new"))


def test_evidence_records_variant_and_step() -> None:
    f = old_finding("jaipur", 2)
    assert document_identity(f) == ("jaipur", 2)
    assert {(e["side"], e["status"]) for e in f["evidence"]} == {("local", 200), ("live", 500)}


def test_500_then_200_at_the_same_urls_is_fixed(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 200, LIVE)])
    diff = retest(tmp_path, [old_finding()], [])
    assert counts(diff) == (1, 0, 0, 0)


def test_persistent_500_is_still_present_even_with_a_new_request_id(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 500, LIVE, "req-new")])
    diff = retest(tmp_path, [old_finding(request_id="req-old")], [old_finding(request_id="req-new")])
    assert counts(diff) == (0, 0, 1, 0)


def test_skipped_navigation_is_not_verified(tmp_path: Path) -> None:
    # the 500 was at step 3; this time live failed at step 2 and never got there
    click_failed = StepResult(1, "click", {"value": "#go"}, False, "Timeout 10000ms exceeded.")
    write_new_run(tmp_path, "mumbai",
                  [goto(0, 200, "http://x/"), StepResult(1, "click", {"value": "#go"}, True), goto(2, 200, LOCAL)],
                  [goto(0, 200, "http://x/"), click_failed])
    diff = retest(tmp_path, [old_finding(index=2)], [])
    assert counts(diff) == (0, 1, 0, 0)
    assert diff[NOT_VERIFIED][0]["reason"] == (
        "live stopped at step 2 (click) before reaching step 3: Timeout 10000ms exceeded.")


def test_redirect_to_another_200_page_is_not_verified(tmp_path: Path) -> None:
    elsewhere = "https://app.example.com/"
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 200, elsewhere)])
    diff = retest(tmp_path, [old_finding()], [])
    assert counts(diff) == (0, 1, 0, 0)
    assert diff[NOT_VERIFIED][0]["reason"] == f"live step 1 ended at {elsewhere}, not at {LIVE} as before"


def test_non_2xx_or_no_response_is_not_verified(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, None, LOCAL)], [goto(0, 404, LIVE)])
    reason = retest(tmp_path, [old_finding()], [])[NOT_VERIFIED][0]["reason"]
    assert reason == "local step 1 got no HTTP status: net::ERR_CONNECTION_REFUSED; live step 1 returned HTTP 404"


def test_two_variants_on_the_same_urls_stay_separate(tmp_path: Path) -> None:
    a, b = old_finding("a"), old_finding("b")
    assert _refs_key(a, False) == _refs_key(b, False)  # matching by URLs alone would merge them
    assert finding_key(a) != finding_key(b)
    write_new_run(tmp_path, "a", [goto(0, 200, LOCAL)], [goto(0, 500, LIVE)])
    write_new_run(tmp_path, "b", [goto(0, 200, LOCAL)], [goto(0, 200, LIVE)])
    diff = retest(tmp_path, [a, b], [old_finding("a")])
    assert counts(diff) == (1, 0, 1, 0)
    assert document_identity(diff["fixed"][0]) == ("b", 0)
    assert document_identity(diff["still present"][0]) == ("a", 0)


def test_without_a_replayed_flow_it_is_not_verified(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 200, LIVE)])
    diff = retest(tmp_path, [old_finding()], [], replayed=False)
    assert counts(diff) == (0, 1, 0, 0)
    assert "no saved flow (replay.json)" in diff[NOT_VERIFIED][0]["reason"]


def test_variant_missing_from_the_rerun_is_not_verified(tmp_path: Path) -> None:
    diff = retest(tmp_path, [old_finding("gone")], [])
    assert diff[NOT_VERIFIED][0]["reason"] == (
        "variant 'gone' has no local run this time; variant 'gone' has no live run this time")


def legacy(f: dict[str, Any]) -> dict[str, Any]:
    """The same finding as an older LocalHostage wrote it: no variant, step or status in the evidence."""
    keep = ("kind", "detail", "side", "ref")
    return {**f, "evidence": [{k: e[k] for k in keep} for e in f["evidence"]]}


def test_legacy_finding_that_disappears_is_not_verified(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 200, LIVE)])
    diff = retest(tmp_path, [legacy(old_finding())], [])
    assert counts(diff) == (0, 1, 0, 0)
    assert "does not record its variant and step" in diff[NOT_VERIFIED][0]["reason"]


def test_legacy_finding_still_matches_by_urls(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 500, LIVE)])
    assert counts(retest(tmp_path, [legacy(old_finding())], [old_finding()])) == (0, 0, 1, 0)


def test_other_checks_are_fixed_as_soon_as_they_are_gone(tmp_path: Path) -> None:
    other = {"check_id": "http_error_status", "title": "t", "severity": "high",
             "evidence": [{"kind": "request", "detail": "x", "side": "live", "ref": "https://api/x"}]}
    assert counts(retest(tmp_path, [other], [], replayed=False)) == (1, 0, 0, 0)


def test_cli_and_html_show_not_verified_with_the_reason(tmp_path: Path) -> None:
    write_new_run(tmp_path, "mumbai", [goto(0, 200, LOCAL)], [goto(0, 200, "https://app.example.com/")])
    diff = retest(tmp_path, [old_finding()], [])
    text = format_diff(diff)
    assert "Fixed (0):\nNot verified (1):\n  [HIGH] document_http_error:" in text
    assert "\n      why: live step 1 ended at https://app.example.com/, not at" in text
    assert "Still present (0):\nNew (0):" in text
    html = render_report(make_report(), tmp_path, diff, "20260101-100000")
    assert "Not verified (1)" in html and 'class="diff-group diff-group-not-verified"' in html
    assert "Why: live step 1 ended at https://app.example.com/, not at" in html
