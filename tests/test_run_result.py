"""What Overview says first and which row it marks, from findings the real checks make out of hand-built runs."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from localhostage.capture import RequestRecord
from localhostage.checks.network import check_http_error_status
from localhostage.checks.page import check_document_status_differs, check_page_error_live
from localhostage.config import Config
from localhostage.dashboard.pages import render
from localhostage.dashboard.run_view import run_context
from localhostage.document_status import document_status_finding
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult, save_run
from localhostage.startup_recovery import recovery_finding, startup_report
from localhostage.startup_retry import Attempt
from localhostage.step_failures import blocked_sides, shared_failure_message, step_failure_findings

BASE = {"local": "http://127.0.0.1:5173", "live": "https://shop.example"}
ROUTE = "/hotels/?location=Goa&guests=2"
CONFIG = Config(local_url=BASE["local"], live_url=BASE["live"], flow="x.yaml")
REFUSED = "Page.goto: net::ERR_CONNECTION_REFUSED at http://127.0.0.1:5173/"


def goto(side: str, status: int | None = 200, route: str = "/", index: int = 0, error: str = "", request_id: str = "") -> StepResult:
    url = BASE[side] + route
    failed = status is None or status >= 500
    return StepResult(index, "goto", {"value": route}, not failed, error or (f"HTTP {status} from {url}" if failed else ""), status=status,
                      final_url=url if status else "", responded_at="2026-12-22T22:46:41.872Z" if status else "", request_id=request_id)


def click(index: int, ok: bool = True, selector: str = "#go") -> StepResult:
    return StepResult(index, "click", {"value": selector}, ok, "" if ok else "Page.click: Timeout 1000ms exceeded.")


def pair(local: list[StepResult], live: list[StepResult], variant: str = "default", errors: tuple[list[str], list[str]] = ([], [])) -> RunPair:
    runs = [Run(BASE[s], variant, steps, page_errors=e, requests=[
        RequestRecord("GET", BASE[s] + x.args["value"], "document", x.status, 5.0, "" if x.status else "net::ERR_ABORTED") for x in steps if x.kind == "goto"])
        for s, steps, e in zip(("local", "live"), (local, live), errors)]
    return RunPair(variant, *runs)


def view(folder: Path, pairs: list[RunPair], findings: list[Any] = (), verdict: str = "fail", tab: str = "overview", **report: Any) -> dict[str, Any]:
    run_dir = folder / "20260101-100000"
    for p in pairs:
        for side in ("local", "live"):
            (run_dir / p.variant / side).mkdir(parents=True)
            save_run(getattr(p, side), run_dir / p.variant / side)
    data = {"created": "2026-01-01T10:00:00", "verdict": verdict, "status": "complete", "problems": [], "config": {"local_url": BASE["local"], "live_url": BASE["live"], "flow": "x.yaml"},
            "findings": [f.to_dict() for f in findings], "runs": [{"variant": p.variant, "local": {}, "live": {}} for p in pairs], **report}
    context = run_context(data, run_dir, tab)
    context["html"] = render("run", token="t", running_job=None, **context)
    return context


def said(context: dict[str, Any]) -> tuple[str, list[str]]:
    return "".join(context["result"].title), ["".join(f) for f in context["result"].facts]


def table(context: dict[str, Any], variant: str = "default") -> list[tuple[str, str, str, bool]]:
    rows = next(g["rows"] for g in context["comparison"] if g["name"] == variant)
    return [(r.get("label") or f"{r.get('first', '')} {r['kind']} {r['text']}".strip(),
             *(" · ".join(x for x in (r["cells"][s]["word"], r["cells"][s]["note"]) if x) for s in ("local", "live")), bool(r.get("marked"))) for r in rows]


def test_live_500_leads_with_the_status_and_keeps_urls_in_the_evidence(tmp_path: Path) -> None:
    p = pair([goto("local", 200, ROUTE)], [goto("live", 500, ROUTE, request_id="req-1")], errors=(["Identifier 'X' has already been declared"], []))
    page = view(tmp_path, [p], [document_status_finding(p)], quick_check={"path": ROUTE})
    assert said(page) == ("Live returned HTTP 500", ["Local returned HTTP 200", "Live stopped at step 1"])
    result = page["result"]
    assert (result.link, result.link_text) == ("steps#step-default-live-0", "View failed step")
    assert "".join(page["title"]) == "/hotels/" and page["about"] == "Quick Check with 2 query values"
    live = page["loads"]["sides"][1]
    assert (live["url"], live["request_id"], live["responded"]) == (BASE["live"] + ROUTE, "req-1", "2026-12-22 22:46:41.872 UTC")
    assert page["loads"]["query"] == [("location", "Goa"), ("guests", "2")]
    assert table(page) == [("1 goto /hotels/", "HTTP 200", "HTTP 500 · stopped here", True),
                           ("page error Identifier 'X' has already been declared", "Logged", "Cannot be compared · stopped at step 1", False)]
    before, _, _ = page["html"].partition('class="run-evidence"')
    assert "location=Goa" not in before, "the query values are only in the evidence"


@pytest.mark.parametrize("local, live, title, facts", [
    (500, 200, "Local returned HTTP 500", ["Live returned HTTP 200", "Local stopped at step 1"]),
    (500, 500, "Both sides returned HTTP 500", ["Both stopped at step 1", "Not a difference between local and live"]),
    (502, 500, "Local returned HTTP 502, live returned HTTP 500", ["Both stopped at step 1", "Not a difference between local and live"]),
])
def test_other_server_errors_name_the_side(tmp_path: Path, local: int, live: int, title: str, facts: list[str]) -> None:
    p = pair([goto("local", local)], [goto("live", live)])
    assert said(view(tmp_path, [p], [document_status_finding(p)], quick_check={"path": "/"})) == (title, facts)


def test_a_404_did_not_stop_the_run_and_is_not_said_to(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live", 404)])
    page = view(tmp_path, [p], check_document_status_differs(p, CONFIG), quick_check={"path": "/"})
    assert said(page) == ("Live returned HTTP 404", ["Local returned HTTP 200"])
    assert table(page)[0] == ("1 goto /", "HTTP 200", "HTTP 404", True) and page["result"].link == "steps#step-default-live-0"


def test_a_live_crash_on_a_200_leads_with_the_recorded_error(tmp_path: Path) -> None:
    error = "Cannot read properties of null (reading 'price')"
    p = pair([goto("local")], [goto("live")], errors=([], [error]))
    page = view(tmp_path, [p], check_page_error_live(p, CONFIG), quick_check={"path": "/"})
    assert said(page) == (error, ["JavaScript error on live, not on local", "Both sides returned HTTP 200"])
    assert page["result"].link == "steps#console-default-live"
    assert table(page) == [("1 goto /", "HTTP 200", "HTTP 200", False), (f"page error {error}", "Not logged", "Logged", True)]


def test_a_second_live_error_is_mentioned_but_not_led_with(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")], errors=([], ["TypeError: first", "RangeError: second"]))
    title, facts = said(view(tmp_path, [p], check_page_error_live(p, CONFIG)))
    assert title == "TypeError: first" and "Other errors were logged on live too" in facts


def test_a_failed_step_names_the_step_and_what_never_ran(tmp_path: Path) -> None:
    p = pair([goto("local"), click(1), click(2, selector="#a"), click(3, selector="#b")], [goto("live"), click(1, False)])
    page = view(tmp_path, [p], step_failure_findings([p]), scope={"planned_steps": 4})
    assert said(page) == ("Live failed at step 2: click #go", ["Local passed it", "Steps 3–4 did not run on live"])
    assert page["result"].detail == "Timeout 1000ms exceeded." and page["result"].link == "steps#step-default-live-1"
    assert [r[2] for r in table(page)[:4]] == ["HTTP 200", "Failed · Timeout 1000ms exceeded.", "Not run · stopped at step 2", "Not run · stopped at step 2"]
    assert [r[3] for r in table(page)] == [False, True, False, False, False]


def test_a_failed_api_request_gets_its_own_marked_row(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")])
    for side, status in (("local", 200), ("live", 500)):
        getattr(p, side).requests.append(RequestRecord("GET", f"{BASE[side]}/api/search?q=rice", "fetch", status, 9.0))
    page = view(tmp_path, [p], check_http_error_status(p, CONFIG), quick_check={"path": "/"})
    assert said(page) == ("Live returned HTTP 500 for GET /api/search", ["Local returned HTTP 200"])
    assert page["result"].link == "requests#req-default-1"
    assert table(page)[1] == ("request GET /api/search", "HTTP 200", "HTTP 500", True)


def test_a_finding_without_its_own_wording_uses_its_title_and_summary(tmp_path: Path) -> None:
    made_up = {"check_id": "localhost_in_bundle", "severity": "high", "title": "Deployed JavaScript points at localhost", "summary": "app.js has it.",
               "suggested_fix": "Set the URL. Then rebuild.", "evidence": [{"kind": "bundle", "side": "live", "detail": 'api="http://localhost:8000"', "ref": "https://shop.example/app.js"}]}
    p = pair([goto("local")], [goto("live")])
    result = run_with(tmp_path, p, made_up)
    assert "".join(result.title) == "Deployed JavaScript points at localhost"
    assert (result.detail, result.look, result.link) == ("app.js has it.", ("Set the URL.",), "")


def test_an_old_finding_that_only_quotes_the_word_localhost_gets_no_advice_to_change_settings(tmp_path: Path) -> None:
    old = {"check_id": "localhost_in_bundle", "severity": "high", "title": "Deployed JavaScript points at localhost", "summary": "2 reference(s).",
           "suggested_fix": "Check the production environment variable. Then rebuild.",
           "evidence": [{"kind": "bundle", "side": "live", "detail": 'e.indexOf("localhost")>=0', "ref": "https://cdn.example/ui.js"}]}
    result = run_with(tmp_path, pair([goto("local")], [goto("live")]), old)
    look = "".join(result.look)
    assert look.startswith("Retest this run.") and "only mentions the word localhost" in look and "environment variable" not in look


def run_with(folder: Path, p: RunPair, finding: dict[str, Any]) -> Any:
    class Stored:
        def to_dict(self) -> dict[str, Any]:
            return finding
    return view(folder, [p], [Stored()], quick_check={"path": "/"})["result"]


# ---- more than one variant ----

def test_a_finding_is_shown_in_its_own_variant_and_quiet_variants_are_one_row(tmp_path: Path) -> None:
    pairs = [pair([goto("local"), click(1)], [goto("live"), click(1)], name, ([], ["boom"] if name == "wheat flour" else [])) for name in ("rice", "wheat flour", "lentils")]
    page = view(tmp_path, pairs, check_page_error_live(pairs[1], CONFIG))
    assert page["result"].variants == ["wheat flour"] and page["result"].link == "steps#console-wheat flour-live"
    assert [(g["name"], g["calm"], len(g["rows"])) for g in page["comparison"]] == [("wheat flour", False, 3), ("rice", True, 1), ("lentils", True, 1)]
    assert table(page, "rice") == [("all 2 steps", "Passed", "Passed", False)]
    assert 'Variant <span class="mono">wheat flour</span></span>' in page["html"] and page["about"] == "Flow with 3 variants"


def test_a_request_finding_takes_the_variant_that_recorded_it(tmp_path: Path) -> None:
    pairs = [pair([goto("local")], [goto("live")], name) for name in ("a", "b")]
    for side, status in (("local", 200), ("live", 500)):
        getattr(pairs[1], side).requests.append(RequestRecord("GET", f"{BASE[side]}/api/b", "fetch", status, 9.0))
    page = view(tmp_path, pairs, check_http_error_status(pairs[1], CONFIG))
    assert page["result"].variants == ["b"] and page["result"].link == "requests#req-b-1"


# ---- blocked, incomplete, retried ----

def test_blocked_says_which_side_did_not_open_and_why(tmp_path: Path) -> None:
    p = pair([goto("local", None, error=REFUSED)], [goto("live")])
    problems = [message for _, message in blocked_sides(p)]
    page = view(tmp_path, [p], verdict="blocked", status="blocked", problems=problems, quick_check={"path": "/"})
    assert said(page) == ("Local did not open: connection refused", ["Live returned HTTP 200", "Nothing was compared"])
    assert page["result"].detail == "" and REFUSED in page["html"].partition('class="run-evidence"')[2]
    assert page["result"].link == "steps#step-default-local-0"
    assert table(page) == [("1 goto /", "Did not open · connection refused", "HTTP 200", True), ("Browser errors", "Cannot be compared · stopped at step 1", "None logged", False)]


def test_blocked_on_both_sides_and_without_recorded_reasons(tmp_path: Path) -> None:
    p = pair([goto("local", None, error=REFUSED)], [goto("live", None, error="Page.goto: Timeout 1000ms exceeded.")])
    both = view(tmp_path / "a", [p], verdict="blocked", status="blocked", problems=[m for _, m in blocked_sides(p)])
    assert said(both) == ("Local and live did not open", ["Local: connection refused", "Live: timed out", "Nothing was compared"])
    bare = view(tmp_path / "b", [p], verdict="blocked", status="blocked", problems=["Something else went wrong."])
    assert said(bare)[0] == "One side could not be opened" and bare["result"].detail == "Something else went wrong."


def test_incomplete_names_the_step_that_failed_on_both_sides(tmp_path: Path) -> None:
    p = pair([goto("local"), click(1, False)], [goto("live"), click(1, False)])
    page = view(tmp_path, [p], verdict="incomplete", status="incomplete", problems=[shared_failure_message(p)], scope={"planned_steps": 4})
    assert said(page) == ("Both sides stopped at step 2: click #go", ["Steps 3–4 did not run on either side"])
    rows = table(page)
    assert rows[1][3] and rows[2][1:3] == ("Not run · stopped at step 2",) * 2
    assert page["comparison"][0]["rows"][2]["last"] == 4, "steps nobody recorded are one row"


def retried(first: Attempt, status: int = 200) -> RunPair:
    p = pair([goto("local")], [goto("live", status)])
    p.live.attempts = [first, Attempt(2, "ok" if status == 200 else "http_error", status, 9.0)]
    p.live.requests.insert(0, RequestRecord("GET", BASE["live"] + "/", "document", first.status, 5.0, "" if first.status else "net::ERR_ABORTED"))
    return p


def test_a_recovered_retry_shows_both_attempts_once_and_keeps_the_verdict(tmp_path: Path) -> None:
    p = retried(Attempt(1, "http_error", 503, 12.0))
    page = view(tmp_path, [p], [recovery_finding(p)], quick_check={"path": "/"}, startup_retry=startup_report([p]))
    assert said(page) == ("Live returned HTTP 503 on its first load", ["The one retry returned HTTP 200", "The first failure still counts"])
    assert table(page)[0] == ("1 goto /", "HTTP 200", "HTTP 200 · on the retry", True)
    assert "The verdict stays Fail" in page["html"] and page["html"].count("Attempt 1: HTTP 503") == 1 == page["html"].count("Attempt 2: HTTP 200")


def test_a_retry_after_a_timeout_stays_incomplete(tmp_path: Path) -> None:
    p = retried(Attempt(1, "timeout", None, 1000.0))
    page = view(tmp_path, [p], verdict="incomplete", status="incomplete", problems=["Variant 'default': ..."], startup_retry=startup_report([p]))
    assert said(page)[0] == "Live timed out on its first load" and page["result"].link.startswith("requests#req-default-")
    assert "The verdict stays Incomplete" in page["html"]


def test_no_retry_section_when_no_retry_ran(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live", 500)])
    p.live.attempts = [Attempt(1, "http_error", 500, 12.0)]
    html = view(tmp_path, [p], [document_status_finding(p)], quick_check={"path": "/"}, startup_retry=startup_report([p]))["html"]
    assert 'class="startup-retry"' not in html and "Attempt 1" not in html
    assert "Not retried. Only a timeout or HTTP 502, 503 and 504 are tried again." in html.partition('class="run-evidence"')[2]


# ---- pass, long flows, old reports ----

def test_a_pass_says_what_it_checked(tmp_path: Path) -> None:
    p = pair([goto("local")], [goto("live")], errors=(["shared"], ["shared"]))
    scope = {"summary": "1 route checked · 0 interactions executed", "outside": "Other routes and flows were outside this run.", "planned_steps": 1}
    page = view(tmp_path / "a", [p], verdict="pass", quick_check={"path": "/"}, scope=scope)
    assert said(page) == ("No differences found on /", ["Local 200", "Live 200"])
    assert ["".join(part) for part in page["covered"]] == ["1 route checked", "0 interactions"]
    assert page["result"].link == "" and table(page)[1] == ("page error shared", "Logged", "Logged", False)
    old = view(tmp_path / "b", [p], verdict="pass", quick_check={"path": "/"})
    assert said(old) == said(page), "what an older report did record reads the same"


def test_uneventful_stretches_of_a_long_flow_are_folded(tmp_path: Path) -> None:
    steps = lambda side: [goto(side), *(click(i) for i in range(1, 9))]
    p = pair(steps("local"), [*steps("live")[:6], click(6, False)])
    page = view(tmp_path, [p], step_failure_findings([p]))
    rows = page["comparison"][0]["rows"]
    assert [(r.get("first"), r.get("last"), bool(r.get("marked"))) for r in rows] == [(1, 6, False), (7, 7, True), (8, 9, False), (None, None, False)]


def test_a_report_without_newer_fields_still_reads_well(tmp_path: Path) -> None:
    p = pair([goto("local", 200, ROUTE)], [goto("live", 500, ROUTE)])
    finding = document_status_finding(p).to_dict()
    for e in finding["evidence"]:
        for key in ("variant", "step_index", "status"):
            e.pop(key)
    for run in (p.local, p.live):
        run.steps[0].status, run.steps[0].final_url, run.steps[0].responded_at = None, "", ""
    result = run_with(tmp_path, p, finding)
    assert "".join(result.title) == "The page returned HTTP 500 on live but HTTP 200 on local"
    assert result.detail == "" and result.link.startswith("requests#")
    assert "".join(result.look) == "Open the live server's logs and find GET /hotels/."
