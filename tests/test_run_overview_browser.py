"""Run Overview's two lanes in Chromium, built from real fixture runs (real CLI, real servers, no hand-written run data)."""
from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from localhostage import cli, startup_retry
from localhostage.dashboard.server import DashboardServer
from localhostage.runs import list_run_dirs
from tests.flaky_site import FlakySite
from tests.test_quick_check_browser import PAGE, Site

pytestmark = pytest.mark.browser

QA_DIR = Path(__file__).resolve().parent.parent / "runs" / "qa-p10-t2"  # runs/ is gitignored
CRASH_PAGE = b"<html><body><h1>ok</h1><script>null.missingField.read()</script></body></html>"
FLOW = 'name: search\nsteps:\n  - goto: /search\n  - click: "#missing"\n  - fill: {selector: "#q", value: rice}\n  - wait_for: "#results"\n'


def serve(site: Site) -> Site:
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


def newest(out: Path) -> Path:
    return list_run_dirs(out)[-1]


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    """One real run per case, all in one runs folder, and one dashboard that serves them."""
    root = tmp_path_factory.mktemp("overview")
    out = root / "runs"
    names: dict[str, str] = {}
    base = {"/": (200, PAGE), "/search": (200, PAGE)}
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    dead_url = f"http://127.0.0.1:{dead.getsockname()[1]}"
    dead.close()  # nothing listens here now: a real refused connection
    sites = [serve(Site(dict(base))), serve(Site({**base, "/search": (200, CRASH_PAGE)})), serve(Site(dict(base)))]
    local, crash, same = sites
    flaky = FlakySite(["503"]).start()
    flaky_local = FlakySite().start()
    (root / "flow.yaml").write_text(FLOW, encoding="utf-8")
    (root / "localhostage.yaml").write_text(f"local_url: {local.url}\nlive_url: {same.url}\nflow: flow.yaml\n", encoding="utf-8")
    old_cwd, old_delay = os.getcwd(), startup_retry.RETRY_DELAY_S
    os.chdir(root)
    startup_retry.RETRY_DELAY_S = 0.05
    try:
        def check(case: str, *args: str) -> int:
            code = cli.main(["check", "--out", str(out), "--timeout", "3", *args])
            names[case] = newest(out).name
            return code

        assert check("crash", "--local", local.url, "--live", crash.url, "--path", "/search") == 1
        assert check("pass", "--local", local.url, "--live", same.url, "--path", "/") == 0
        assert check("blocked", "--local", dead_url, "--live", same.url, "--path", "/") == 2
        assert check("incomplete", "--config", "localhostage.yaml") == 2
        assert check("recovered", "--local", flaky_local.url, "--live", flaky.url, "--retry-live-once") == 1
    finally:
        os.chdir(old_cwd)
        startup_retry.RETRY_DELAY_S = old_delay
    dash = DashboardServer(out, root, 0)
    threading.Thread(target=dash.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield {"browser": browser, "base": f"http://127.0.0.1:{dash.server_port}", "out": out, "names": names}
        browser.close()
    for s in (*sites, flaky, flaky_local, dash):
        s.shutdown()
        s.server_close()


def open_run(runs: dict, case: str, tab: str = "overview", width: int = 1280) -> tuple[Page, dict]:
    page = runs["browser"].new_page(viewport={"width": width, "height": 900})
    name = runs["names"][case]
    page.goto(f"{runs['base']}/runs/{name}/{tab}")
    return page, json.loads((runs["out"] / name / "report.json").read_text(encoding="utf-8"))


def recorded_steps(runs: dict, case: str, side: str) -> list[dict]:
    path = runs["out"] / runs["names"][case] / "default" / side / "run.json"
    return json.loads(path.read_text(encoding="utf-8"))["steps"]


def lane_rows(page: Page) -> list[dict]:
    return page.evaluate("""() => [...document.querySelectorAll('.lane-row[data-step]')].map(r => ({
        step: r.dataset.step, first: r.classList.contains('lane-first'),
        local: r.querySelector('.lane-side-local')?.dataset.state || '', live: r.querySelector('.lane-side-live')?.dataset.state || '',
        kinds: [...r.querySelectorAll('.lane-cell .mono')].map(e => e.textContent.trim())}))""")


def overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def follow(page: Page, link_text: str) -> str:
    """Click a link on the overview; return the id of the element it must land on, after checking it is visible."""
    page.click(f".first-mark >> text={link_text}")
    target = page.url.split("#", 1)[1]
    assert page.locator(f"#{target}").is_visible(), f"{target} is not visible after the link"
    return target


def check_lanes_match_run_data(runs: dict, case: str, page: Page) -> None:
    rows = [r for r in lane_rows(page) if r["step"] != "browser"]
    local, live = recorded_steps(runs, case, "local"), recorded_steps(runs, case, "live")
    report = json.loads((runs["out"] / runs["names"][case] / "report.json").read_text(encoding="utf-8"))
    assert len(rows) == max(report["scope"]["planned_steps"], len(local), len(live))
    for i, row in enumerate(rows):
        for side, steps in (("local", local), ("live", live)):
            expected = ("ok" if steps[i]["ok"] else "failed") if i < len(steps) else "unreached"
            assert row[side] == expected, f"step {i + 1} {side}"
        if i < len(local):
            assert local[i]["kind"] in row["kinds"]
        if i < len(live):
            assert live[i]["kind"] in row["kinds"]


# ---- live-only failure: HTTP 200 on both sides, the live browser throws ----

def test_live_only_crash_with_http_200_marks_the_page_row_and_links_to_a_request(runs: dict) -> None:
    page, report = open_run(runs, "crash")
    check_lanes_match_run_data(runs, "crash", page)
    assert [s["status"] for s in recorded_steps(runs, "crash", "live")] == [200]  # the premise: the document loaded
    assert page.inner_text(".verdict-line .verdict").lower() == "fail"
    assert report["findings"], "the fixture must give a finding"
    marked = [r["step"] for r in lane_rows(page) if r["first"]]
    assert len(marked) == 1
    row_text = page.inner_text(".lane-first")
    assert "first difference" in row_text.lower() and "0 browser errors" in row_text and "1 browser error," in row_text
    assert page.locator(".lane-first.lane-browser").count() == 1  # a page error belongs to no step
    assert "HTTP 200" in page.inner_text(".lane-row[data-step='1'] .lane-side-live")
    assert page.locator(".lane-evidence .mono").first.inner_text() == report["findings"][0]["check_id"]
    target = follow(page, "Go to live console errors")
    assert target == "console-default-live" and "missingField" in page.inner_text(f"#{target}")
    assert page.url.split("/")[-1].startswith("steps#")


# ---- scoped pass ----

def test_scoped_pass_marks_no_row_and_says_what_it_covered(runs: dict) -> None:
    page, report = open_run(runs, "pass")
    check_lanes_match_run_data(runs, "pass", page)
    assert report["verdict"] == "pass" and report["findings"] == []
    assert page.locator(".lane-first").count() == 0 and page.locator(".first-flag").count() == 0
    assert "No finding cites a step or request" in page.inner_text(".lane-evidence")
    assert "1 route checked · 0 interactions executed" in page.inner_text(".scope")
    assert "Other routes and flows were outside this run" in page.inner_text(".scope")


# ---- blocked ----

def test_blocked_run_marks_the_unopened_side_and_does_not_look_like_a_pass(runs: dict) -> None:
    page, _ = open_run(runs, "blocked")
    check_lanes_match_run_data(runs, "blocked", page)
    assert page.inner_text(".verdict-line .verdict").lower() == "blocked"
    assert "Not a pass" in page.inner_text(".not-pass")
    assert page.locator(".lane-first").count() == 0
    assert "Nothing was compared far enough" in page.inner_text(".lane-evidence")
    local_cell = page.locator(".lane-row[data-step='1'] .lane-side-local")
    assert local_cell.get_attribute("data-state") == "failed"
    page.click(".lane-row[data-step='1'] .lane-side-local a")
    target = page.url.split("#", 1)[1]
    assert target == "step-default-local-0" and page.locator(f"#{target}").is_visible()
    assert "failed" in page.inner_text(f"#{target}")


# ---- incomplete: steps the flow never reached ----

def test_incomplete_run_labels_the_steps_that_were_never_reached(runs: dict) -> None:
    page, _ = open_run(runs, "incomplete")
    check_lanes_match_run_data(runs, "incomplete", page)
    rows = {r["step"]: r for r in lane_rows(page)}
    assert rows["2"]["local"] == "failed" and rows["2"]["live"] == "failed"
    assert rows["3"]["local"] == "unreached" and rows["4"]["live"] == "unreached"
    assert "not reached" in page.inner_text(".lane-row[data-step='3']") and "stopped at step 2" in page.inner_text(".lane-row[data-step='3']")
    assert "Comparison incomplete" in page.inner_text("h1")
    assert "steps 3-4 not run on local or live" in page.inner_text(".scope")
    page.click(".lane-row[data-step='3'] .lane-side-live a")
    target = page.url.split("#", 1)[1]
    # an unreached step has no record; the link goes to the step the live side stopped at
    assert target == "step-default-live-1" and page.locator(f"#{target}").is_visible()
    assert "failed click #missing" in page.inner_text(f"#{target}")


# ---- recovery on retry ----

def test_recovered_retry_shows_both_attempts_and_keeps_the_failing_verdict(runs: dict) -> None:
    page, report = open_run(runs, "recovered")
    check_lanes_match_run_data(runs, "recovered", page)
    assert report["verdict"] == "fail" and report["startup_retry"]["variants"][0]["result"] == "recovered"
    assert page.inner_text(".verdict-line .verdict").lower() == "fail"
    attempts = page.locator(".lane-row[data-step='1'] .lane-attempts li").all_inner_texts()
    assert len(attempts) == 2 and attempts[0].startswith("Attempt 1: HTTP 503") and attempts[1].startswith("Attempt 2: HTTP 200")
    assert page.locator(".lane-side-local .lane-attempts").count() == 0
    assert "Recovered on retry" in page.inner_text(".startup-retry")
    assert page.locator(".startup-attempts li").count() == 2
    assert "live_first_load_failed" in page.inner_text(".lane-evidence")
    assert len([r for r in lane_rows(page) if r["first"]]) == 1
    target = follow(page, "Go to request")
    assert target.startswith("req-") and page.url.split("/")[-1].startswith("requests#")
    assert "503" in page.inner_text(f"#{target}")


# ---- layout and screenshots ----

@pytest.mark.parametrize("case", ["crash", "pass", "blocked", "incomplete", "recovered"])
@pytest.mark.parametrize("width", [1280, 390])
def test_no_sideways_scroll_and_screenshots(runs: dict, case: str, width: int) -> None:
    page, _ = open_run(runs, case, width=width)
    assert overflow(page) <= 0, f"{case} scrolls sideways at {width}px"
    assert page.locator(".first-diff").is_visible()
    QA_DIR.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(QA_DIR / f"overview-{case}-{width}.png"), full_page=True)


# ---- blocked and recovered after the paper theme ----

def test_blocked_run_is_not_styled_or_worded_as_a_pass(runs: dict) -> None:
    page, _ = open_run(runs, "blocked")
    assert page.inner_text(".verdict-line .verdict").strip().lower() == "blocked"
    assert page.locator(".verdict-line .verdict").evaluate("e => getComputedStyle(e).borderTopStyle") == "dashed"
    assert page.get_by_text("Not compared", exact=False).first.is_visible()
    assert page.locator(".lane-first").count() == 0  # nothing was compared, so no row is marked


def test_attempt_list_is_inset_from_its_cell_edge(runs: dict) -> None:
    page, _ = open_run(runs, "recovered")
    box = page.evaluate("""() => { const ol = document.querySelector('.lane-attempts'), li = ol.querySelector('li');
        return {cell: ol.closest('.lane-cell').getBoundingClientRect().left, marker: li.getBoundingClientRect().left} }""")
    assert box["marker"] - box["cell"] >= 16, "attempt numbers touch the cell border"


@pytest.mark.parametrize("width", [1280, 390])
def test_live_line_runs_beside_local_until_the_marked_row(runs: dict, width: int) -> None:
    def gaps(case: str) -> list[int]:
        page, _ = open_run(runs, case, width=width)
        return page.evaluate("""() => [...document.querySelectorAll('.lane-row')].map(r => {
            const x = s => { const b = r.querySelector(s).getBoundingClientRect(); return b.left + b.width / 2; };
            return Math.round(x('.stop-live') - x('.stop-local')); })""")

    crash, same, blocked = gaps("crash"), gaps("pass"), gaps("blocked")
    assert crash[-1] > 2 * crash[0] > 0, "the Page row holds the difference, so live is apart there"
    assert len(set(same)) == 1 and set(blocked) == set(same), "nothing was found to differ, so the lines stay together"


def test_page_row_links_to_the_console_and_the_requests_it_counts(runs: dict) -> None:
    page, _ = open_run(runs, "crash")
    page.click(".lane-browser .lane-side-live a:has-text('1 browser error')")
    assert page.url.endswith("/steps#console-default-live") and page.locator("#console-default-live").is_visible()
    page, _ = open_run(runs, "crash")
    page.click(".lane-browser .lane-side-live a:has-text('request')")
    assert page.url.endswith("/requests")
