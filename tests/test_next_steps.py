"""What a run tells someone to do next, from findings the real checks make out of hand-built runs."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.checks.network import check_cors_blocked, check_http_error_status, check_slow_response, check_wrong_api_host
from localhostage.checks.page import check_console_error_live, check_page_error_live
from localhostage.config import Config
from localhostage.document_status import document_status_finding
from localhostage.pair import RunPair
from localhostage.run_outcome import outcome
from localhostage.runner import StepResult
from localhostage.step_failures import blocked_sides, step_failure_findings
from tests.test_run_result import BASE, CONFIG, REFUSED, ROUTE, click, goto, pair, said, view

AT = "2026-12-22 22:46:41 UTC"
NULL_ERROR = "Cannot read properties of null (reading 'price')"
API = "https://api.shop.example"
OLD_API = "https://old-api.example"
API_CONFIG = Config(local_url=BASE["local"], live_url=BASE["live"], flow="x.yaml", expected_api_host="api.shop.example")
LOAD_500 = "Failed to load resource: the server responded with a status of 500 (Internal Server Error)"


def answers(context: dict[str, Any]) -> dict[str, str]:
    return {label: "".join(text) for label, text in context["result"].answers}


def wait_for(index: int, ok: bool = True) -> StepResult:
    return StepResult(index, "wait_for", {"value": "#results"}, ok, "" if ok else "Page.wait_for_selector: Timeout 1000ms exceeded.")


def log(p: RunPair, side: str, text: str) -> None:
    getattr(p, side).console.append(ConsoleRecord("error", text))


def call(p: RunPair, side: str, method: str, url: str, status: int | None, kind: str = "fetch", failure: str = "") -> None:
    getattr(p, side).requests.append(RequestRecord(method, url, kind, status, 5.0, failure))


def messages(context: dict[str, Any], side: str) -> list[tuple[str, str]]:
    return [(m["label"], m["note"]) for m in context["steps"][0]["messages"][side]]


# ---- a page the live server failed to answer ----

def live_500(request_id: str = "") -> RunPair:
    p = pair([goto("local", 200, ROUTE)], [goto("live", 500, ROUTE, request_id=request_id)], errors=(["Identifier 'X' has already been declared"], []))
    log(p, "live", LOAD_500)
    return p


def test_a_live_500_points_at_the_one_log_entry_and_does_not_guess_a_cause(tmp_path: Path) -> None:
    p = live_500("req-1")
    said_next = answers(view(tmp_path, [p], [document_status_finding(p)], quick_check={"path": ROUTE}))
    assert said_next["Look first"] == f"Open the live server's logs at {AT} and find GET /hotels/, request ID req-1."
    assert said_next["Not known"] == "Why the server failed. The run only saw its answer, HTTP 500."
    assert said_next["Verify the fix"] == ("Retest: step 1, goto /hotels/, should return HTTP 200 on live. "
                                           "That shows the page opens. It does not test what the page does.")


@pytest.mark.parametrize("tab", ["overview", "steps"])
def test_a_request_id_that_was_not_recorded_leaves_no_label(tmp_path: Path, tab: str) -> None:
    p = live_500()
    page = view(tmp_path, [p], [document_status_finding(p)], quick_check={"path": ROUTE}, tab=tab)
    assert "request id" not in page["html"].split("<main", 1)[1].lower()
    assert answers(page)["Look first"] == f"Open the live server's logs at {AT} and find GET /hotels/."


def test_a_flow_that_stopped_on_a_500_also_has_to_run_its_other_steps(tmp_path: Path) -> None:
    p = pair([goto("local"), click(1), wait_for(2)], [goto("live", 500)])
    verify = answers(view(tmp_path, [p], [document_status_finding(p)]))["Verify the fix"]
    assert verify == "Retest: step 1, goto /, should return HTTP 200 on live, and steps 2–3 should run."


def test_the_local_error_is_not_offered_as_the_reason_for_the_live_500(tmp_path: Path) -> None:
    p = live_500()
    page = view(tmp_path, [p], [document_status_finding(p), *check_console_error_live(p, CONFIG)], quick_check={"path": ROUTE}, tab="steps")
    assert messages(page, "local") == [("Cannot be compared", "Live stopped at step 1 (HTTP 500) and never ran this page. It does not explain the live error.")]
    assert messages(page, "live") == [("Same event", "This message is about the HTTP 500 at step 1.")]
    failed = page["steps"][0]["failed"]
    assert [(f["side"], f["n"], f["reason"]) for f in failed] == [("live", 1, "HTTP 500")]
    assert page["html"].count(BASE["live"] + ROUTE.replace("&", "&amp;")) == 1, "the full address of a load is written once per side"


def test_two_500s_are_not_tied_to_one_console_message(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")])
    for path in ("/api/a", "/api/b"):
        call(p, "live", "GET", BASE["live"] + path, 500)
        log(p, "live", LOAD_500)
    assert {label for label, _ in messages(view(tmp_path, [p], check_http_error_status(p, CONFIG), tab="steps"), "live")} == {"Only on live"}


# ---- the page loaded, and then its script failed ----

def crash(stack: str = "") -> RunPair:
    steps = lambda side, ok: [goto(side), click(1), wait_for(2, ok)]
    p = pair(steps("local", True), steps("live", False), errors=([], [NULL_ERROR]))
    if stack:
        log(p, "live", f"TypeError: {NULL_ERROR}\n    at {stack}")
    return p


def test_a_crash_names_the_step_that_never_got_its_result(tmp_path: Path) -> None:
    p = crash()
    page = view(tmp_path, [p], check_page_error_live(p, CONFIG))  # a run with this finding does not list the step as another one
    title, facts = said(page)
    assert title == NULL_ERROR and facts[1:] == ["Both sides returned HTTP 200", "Live stopped at step 3, before #results appeared"]
    assert answers(page) == {
        "Look first": "Repeat steps 1–3 on live with the browser console open. It shows the file and line; this run recorded only the message.",
        "Not known": "What caused the error, and whether it is why step 3 failed.",
        "Verify the fix": "Retest: the error should be gone and step 3, wait_for #results, should pass on live. HTTP 200 alone is not enough."}


def test_a_crash_with_a_logged_stack_points_at_the_line(tmp_path: Path) -> None:
    p = crash(f"total ({BASE['live']}/app.js:12:28)")
    page = view(tmp_path, [p], check_page_error_live(p, CONFIG))
    assert answers(page)["Look first"] == "Start at /app.js:12:28 in total, the top of the stack logged with this error."


def test_a_crash_in_a_quick_check_says_that_a_200_is_not_enough(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")], errors=([], [NULL_ERROR]))
    verify = answers(view(tmp_path, [p], check_page_error_live(p, CONFIG), quick_check={"path": "/"}))["Verify the fix"]
    assert verify == "Retest: the error should be gone. HTTP 200 alone is not enough."


# ---- the frontend calls another API than the one in the config ----

def wrong_host(status: int | None = 200) -> tuple[RunPair, list[Any]]:
    p = pair([goto("local")], [goto("live")])
    call(p, "local", "GET", f"{API}/search?q=rice", 200)
    call(p, "live", "GET", f"{OLD_API}/search?q=rice", status, failure="" if status else "net::ERR_FAILED")
    if status is None:
        log(p, "live", f"Access to fetch at '{OLD_API}/search?q=rice' from origin '{BASE['live']}' has been blocked by CORS policy: No header.")
    return p, [*check_cors_blocked(p, API_CONFIG), *check_wrong_api_host(p, API_CONFIG)]


def host_view(folder: Path, p: RunPair, findings: list[Any]) -> dict[str, Any]:
    config = {"local_url": BASE["local"], "live_url": BASE["live"], "flow": "x.yaml", "expected_api_host": "api.shop.example"}
    return view(folder, [p], findings, config=config)


def test_a_wrong_api_host_shows_both_hosts_and_what_to_retest(tmp_path: Path) -> None:
    page = host_view(tmp_path, *wrong_host())
    assert said(page) == ("Live called old-api.example, not api.shop.example", ["The request was GET /search", "It answered HTTP 200"])
    assert answers(page) == {
        "Look first": "Check the API URL the live frontend is configured with. It should point to api.shop.example.",
        "Not known": "Where the frontend gets old-api.example from. The scan reported no built file that names it.",
        "Verify the fix": "Retest: the same interaction should send GET /search to api.shop.example."}


def test_a_wrong_host_leads_over_the_cors_error_it_caused(tmp_path: Path) -> None:
    p, findings = wrong_host(None)
    assert [f.check_id for f in findings] == ["cors_blocked", "wrong_api_host"], "the premise: both, about the same request"
    page = host_view(tmp_path, p, findings)
    assert said(page)[0].startswith("Live called old-api.example") and "The browser blocked the answer (CORS)" in said(page)[1]
    assert [(o["finding"]["check_id"], o["note"]) for o in page["others"]] == [("cors_blocked", "This is about the same request as the result above.")]
    report = {"verdict": "fail", "findings": [f.to_dict() for f in findings]}
    assert outcome(report)[0] == findings[1].title, "History names the same finding"


# ---- a form the flow sent ----

def test_a_form_that_came_back_as_a_500_is_the_result_not_the_step_after_it(tmp_path: Path) -> None:
    p = pair([goto("local"), click(1), wait_for(2)], [goto("live"), click(1), wait_for(2, False)])
    for side, status in (("local", 200), ("live", 500)):
        call(p, side, "POST", f"{BASE[side]}/book/", status, "document")
    page = view(tmp_path, [p], step_failure_findings([p]))
    assert said(page) == ("Live returned HTTP 500 for POST /book/", ["Local returned HTTP 200", "Live stopped at step 3, before #results appeared"])
    assert page["result"].link.startswith("requests#req-default-")
    assert answers(page)["Look first"] == f"Open the live server's logs and find POST /book/ after {AT}, when step 1 loaded."


@pytest.mark.parametrize("steps, frame", [
    (lambda ok: [wait_for(1, ok)], "/widget"),  # nothing was clicked, so the flow did not go there
    (lambda ok: [click(1), wait_for(2, ok)], "https://ads.example/frame"),
])
def test_a_broken_embedded_frame_is_not_taken_for_the_page_the_flow_went_to(tmp_path: Path, steps: Any, frame: str) -> None:
    p = pair([goto("local"), *steps(True)], [goto("live"), *steps(False)])
    call(p, "local", "GET", frame if ":" in frame else BASE["local"] + frame, 200, "document")
    call(p, "live", "GET", frame if ":" in frame else BASE["live"] + frame, 500, "document")
    page = view(tmp_path, [p], step_failure_findings([p]))
    assert said(page)[0] == f"Live failed at step {len(p.live.steps)}: wait_for #results" and page["result"].link.startswith("steps#step-")


# ---- findings that have nothing to do with each other, and checks that can only guess ----

def test_independent_findings_stay_apart(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")], errors=([], [NULL_ERROR]))
    call(p, "local", "GET", f"{BASE['local']}/api/search", 200)
    call(p, "live", "GET", f"{BASE['live']}/api/search", 500)
    page = view(tmp_path, [p], [*check_http_error_status(p, CONFIG), *check_page_error_live(p, CONFIG)])
    assert [(o["finding"]["check_id"], o["note"]) for o in page["others"]] == [("page_error_live", "")]
    assert NULL_ERROR in page["html"].replace("&#39;", "'") and "browser console open" in "".join(page["others"][0]["look"])


def test_a_check_that_can_only_list_causes_gives_no_advice(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")])
    call(p, "live", "GET", f"{BASE['live']}/api/search", 200)
    p.live.requests[-1].duration_ms = 60_000.0
    findings = check_slow_response(p, CONFIG)
    assert findings and "Look first" not in answers(view(tmp_path, [p], findings))


# ---- nothing found, and nothing compared ----

def test_a_route_only_pass_says_what_it_did_not_check(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")])
    scope = {"summary": "1 route checked · 0 interactions executed", "outside": "Other routes and flows were outside this run.", "planned_steps": 1}
    page = view(tmp_path, [p], verdict="pass", quick_check={"path": "/"}, scope=scope)
    assert answers(page) == {"Not checked": "Other pages, signing in, anything behind a click, and whether this page shows the right content."}


def test_a_blocked_run_says_what_is_missing_once(tmp_path: Path) -> None:
    p = pair([goto("local", None, error=REFUSED)], [goto("live")], errors=([], ["boom"]))
    report = {"verdict": "blocked", "status": "blocked", "problems": [m for _, m in blocked_sides(p)], "quick_check": {"path": "/"}}
    page = view(tmp_path / "a", [p], **report)
    assert answers(page)["Look first"] == "Start the local server, or correct its URL in a new check."
    assert answers(page)["Missing"] == "Every step, request and browser error of the page on local. This is not a pass."
    steps = view(tmp_path / "b", [p], tab="steps", **report)
    assert "Every step, request" not in steps["html"], "Overview has said it"
    assert (steps["steps"][0]["title"], [f["reason"] for f in steps["steps"][0]["failed"]]) == ("Local stopped at step 1", ["connection refused"])
    assert messages(steps, "live") == [("Cannot be compared", "Local stopped at step 1 (it did not open) and never ran this page.")]


def test_a_live_error_is_not_called_a_difference_when_local_never_ran_the_page(tmp_path: Path) -> None:
    p = pair([goto("local", 500)], [goto("live")], errors=([], ["boom"]))
    page = view(tmp_path, [p], [document_status_finding(p), *check_page_error_live(p, CONFIG)], quick_check={"path": "/"})
    assert said(page)[0] == "Local returned HTTP 500"
    assert page["others"][0]["note"] == "Local stopped at step 1 and never ran this page, so this may not be a difference."
