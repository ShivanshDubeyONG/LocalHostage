import re
from pathlib import Path

from localhostage.capture import ConsoleRecord
from localhostage.dashboard.pages import render
from localhostage.dashboard.run_view import run_context
from localhostage.flow import Flow, Step, Variant
from localhostage.pair import RunPair
from localhostage.report_html import render_report
from localhostage.run_scope import browser_errors, build_scope, format_errors, format_scope
from localhostage.runner import Run, StepResult, save_run

SEARCH = Flow("search", [Step("goto", {"value": "/search"}), Step("fill", {"selector": "#q", "value": "x"}),
                         Step("click", {"selector": "#go"}), Step("expect_text", {"selector": "#r", "text": "x"})],
              [Variant("default")])
QUICK = Flow("quick check /", [Step("goto", {"value": "/"})], [Variant("default")])


def goto(status: int | None = 200, ok: bool = True, error: str = "") -> StepResult:
    return StepResult(0, "goto", {"value": "/"}, ok, error=error, status=status)


def run(url: str, steps: list[StepResult], page_errors: list[str] = (), console: list[ConsoleRecord] = ()) -> Run:
    return Run(url=url, variant="default", steps=steps, page_errors=list(page_errors), console=list(console))


def flow_steps(stop_at: int | None = None) -> list[StepResult]:
    kinds = [("goto", {"value": "/search"}), ("fill", {"selector": "#q"}), ("click", {"selector": "#go"}), ("expect_text", {"selector": "#r"})]
    steps = []
    for i, (kind, args) in enumerate(kinds):
        failed = i == stop_at
        steps.append(StepResult(i, kind, args, not failed, error="Timeout 3000ms exceeded" if failed else "", status=200 if kind == "goto" else None))
        if failed:
            break
    return steps


def test_quick_check_pass_names_the_route_and_what_was_outside() -> None:
    pair = RunPair("default", run("http://l", [goto()]), run("https://v", [goto()]))
    scope = build_scope(QUICK, [pair], "/")
    assert scope["summary"] == "1 route checked · 0 interactions executed"
    assert scope["routes"] == ["/"] and scope["skipped"] == []
    assert format_scope(scope) == "Scope: 1 route checked, 0 interactions executed (/). Other routes and flows were outside this run."


def test_a_500_still_counts_as_a_checked_route() -> None:
    pair = RunPair("default", run("http://l", [goto(200)]), run("https://v", [goto(500)]))
    assert build_scope(QUICK, [pair], "/")["routes"] == ["/"]


def test_saved_flow_counts_only_steps_that_ran_on_both_sides() -> None:
    whole = RunPair("default", run("http://l", flow_steps()), run("https://v", flow_steps()))
    scope = build_scope(SEARCH, [whole])
    assert scope["summary"] == "1 route checked · 3 interactions executed"
    assert scope["outside"].startswith("Only the 4 steps of the flow 'search' were run")


def test_incomplete_flow_lists_the_steps_that_never_ran() -> None:
    both = RunPair("default", run("http://l", flow_steps(stop_at=2)), run("https://v", flow_steps(stop_at=2)))
    scope = build_scope(SEARCH, [both])
    assert scope["summary"] == "1 route checked · 1 interaction executed"
    assert scope["skipped"] == ["variant 'default': step 4 not run on local or live (it stopped at step 3, click: Timeout 3000ms exceeded)"]
    live_only = RunPair("default", run("http://l", flow_steps()), run("https://v", flow_steps(stop_at=1)))
    assert build_scope(SEARCH, [live_only])["skipped"] == [
        "variant 'default': steps 3-4 not run on live (it stopped at step 2, fill: Timeout 3000ms exceeded)"]


def test_shared_errors_are_matched_across_origins() -> None:
    local = run("http://127.0.0.1:8001", [goto()], ["Identifier 'X' has already been declared"],
                [ConsoleRecord("error", "Failed to load http://127.0.0.1:8001/a.js"), ConsoleRecord("log", "hi")])
    live = run("https://app.example", [goto()], ["Identifier 'X' has already been declared"],
               [ConsoleRecord("error", "Failed to load https://app.example/a.js")])
    errors = browser_errors([("default", local, live)])
    assert [(e["kind"], e["where"]) for e in errors] == [("page error", "both"), ("console error", "both")]
    assert "not a local/live difference" in errors[0]["note"]


def test_live_only_and_uncomparable_errors_are_told_apart() -> None:
    live_500 = run("https://v", [goto(500)], console=[ConsoleRecord("error", "the server responded with a status of 500")])
    [e] = browser_errors([("default", run("http://l", [goto()]), live_500)])
    assert e["where"] == "live only" and e["note"] == "Not seen on local."
    dead = run("https://v", [goto(None, ok=False, error="net::ERR_CONNECTION_REFUSED")])
    [e] = browser_errors([("default", run("http://l", [goto()], ["boom"]), dead)])
    assert e["where"] == "local only" and "cannot be compared" in e["note"]
    [e] = browser_errors([("default", run("http://l", [goto()], ["boom"]), run("https://v", [goto(500, ok=False, error="HTTP 500 from https://v/very/long")]))])
    assert e["note"].startswith("Live stopped at step 1 (HTTP 500), so it never ran")
    [e] = browser_errors([("default", run("http://l", [goto()], ["boom"]), None)])
    assert e["note"] == "There is no live record to compare with."


def test_error_text_is_printed_even_with_no_findings() -> None:
    assert format_errors([]) == "Browser errors: none logged on either side."
    errors = browser_errors([("default", run("http://l", [goto()], ["boom"]), run("https://v", [goto()], ["boom"]))])
    assert format_errors(errors).splitlines()[1] == "  page error, both: boom"


def side_summary(url: str) -> dict:
    return {"url": url, "ok": True, "steps": 1, "failed_step": "", "requests": 0, "console_messages": 0, "page_errors": 1, "captures": {}}


def passing_run_folder(base: Path) -> tuple[dict, Path]:
    for side, url in (("local", "http://127.0.0.1:8001"), ("live", "https://app.example")):
        (base / "default" / side).mkdir(parents=True)
        save_run(run(url, [goto()], ["Identifier 'X' has already been declared"]), base / "default" / side)
    pair = RunPair("default", run("http://l", [goto()]), run("https://v", [goto()]))
    report = {"created": "2026-12-21T04:21:14", "status": "complete", "verdict": "pass", "findings": [],
              "config": {"local_url": "http://127.0.0.1:8001", "live_url": "https://app.example", "flow": "(quick check)"},
              "runs": [{"variant": "default", "local": side_summary("http://127.0.0.1:8001"), "live": side_summary("https://app.example")}], "quick_check": {"path": "/"}, "scope": build_scope(QUICK, [pair], "/")}
    return report, base


def test_standalone_report_shows_scope_and_shared_errors_with_working_links(tmp_path: Path) -> None:
    report, folder = passing_run_folder(tmp_path / "20261221-042114")
    html = render_report(report, folder)
    assert '<h1 id="headline">No findings on /</h1>' in html
    assert "1 route checked · 0 interactions executed" in html and "Other routes and flows were outside this run." in html
    assert "Browser errors (1)" in html and "both sides" in html and "Verdict: pass" in html
    for target in re.findall(r'href="#(problems-[^"]+)"', html):
        assert f'id="{target}"' in html


def test_dashboard_overview_links_errors_to_the_steps_tab(tmp_path: Path) -> None:
    report, folder = passing_run_folder(tmp_path / "20261221-042114")
    overview = render("run", token="t", **run_context(report, folder, "overview"))
    assert "<h1>No findings on /</h1>" in overview and "1 route checked · 0 interactions executed" in overview
    listed = re.findall(r'href="steps#(console-[^"]+)"', overview.split('id="browser-errors-h"')[1])
    assert listed == ["console-default-local", "console-default-live"]
    links = re.findall(r'href="steps#(console-[^"]+)"', overview)  # the Page row of the drawing links there too
    assert len(links) == 4
    steps = render("run", token="t", **run_context(report, folder, "steps"))
    for target in links:
        assert f'id="{target}"' in steps
