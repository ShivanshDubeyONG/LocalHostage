"""One run per situation, read in Chromium from the list of projects to the evidence: a clean page, a failure on live, a crash, a run that
could not compare, and the three ways localhost can turn up on a deployed page. Real fixture sites, real pipeline, see case_runs.py."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from localhostage.dashboard.server import DashboardServer
from localhostage.retest import retest_once
from tests.case_runs import (
    CDN, DEPLOYED, GUARD_JS, SEARCH, SEARCH_CRASHES, SEARCH_WORKS, dead_url, docs_site, flow_run, quick_run, search_flow, serve,
)

pytestmark = pytest.mark.browser

TABS = ("overview", "requests", "steps", "retest")
GUARD = 's.indexOf("localhost")>=0||s.indexOf("127.0.0.1")>=0'


def saved_by_an_older_scan(run_dir: Path, bundle: str) -> None:
    """What LocalHostage used to save for this page: any mention of localhost was a high finding."""
    path = run_dir / "report.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report["findings"] = [{"check_id": "localhost_in_bundle", "severity": "high", "confidence": "high", "title": "Deployed JavaScript points at localhost",
                           "summary": "2 reference(s) to localhost in 1 file(s) of the deployed page.", "suggested_fix": "Check the production environment variable.",
                           "evidence": [{"kind": "bundle", "side": "live", "detail": GUARD, "ref": bundle}]}]
    report["verdict"] = "fail"
    path.write_text(json.dumps(report), encoding="utf-8")


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    out = tmp_path_factory.mktemp("results") / "runs"
    api = serve({"/api": (200, b"[]")})
    cdn = serve({"/swagger-ui-bundle.js": (200, GUARD_JS)}, CDN)
    baked = f'const api="{api.url}";window.search=()=>fetch(api+"/api");'.encode()
    calls = f'const at=[{api.url.split(":")[-1]}];fetch("http:/"+"/127.0.0.1:"+at[0]+"/api",{{mode:"no-cors"}})'.encode()
    sites = {"docs_local": docs_site(cdn), "docs": docs_site(cdn, DEPLOYED), "works": serve(SEARCH_WORKS), "crashes": serve(SEARCH_CRASHES, DEPLOYED),
             "http500": serve({"/search": (500, b"<h1>Server Error</h1>")}, DEPLOYED),
             "baked": serve({"/search": (200, SEARCH), "/app.js": (200, baked)}, DEPLOYED),
             "calls": serve({"/search": (200, SEARCH), "/app.js": (200, calls)}, DEPLOYED)}
    at = {name: site.url for name, site in sites.items()}
    made: dict[str, Path] = {"old": quick_run(out, at["docs_local"], at["docs"], "/docs")}
    saved_by_an_older_scan(made["old"], f"{cdn.url}/swagger-ui-bundle.js")
    time.sleep(1.1)  # the folder name is the time in seconds, and the list has to know which run is newer
    made["docs"] = retest_once(str(made["old"]), note=lambda _: None)[2].parent
    for case in ("http500", "baked", "calls"):
        made[case] = quick_run(out / case, at["works"], at[case], "/search")
    made["blocked"] = quick_run(out / "blocked", dead_url(), at["docs"], "/docs")
    made["crashes"] = flow_run(out / "crashes", at["works"], at["crashes"], search_flow())
    made["incomplete"] = flow_run(out / "incomplete", at["works"], at["works"], search_flow("#never"))
    servers = {folder: DashboardServer(folder, out.parent, 0) for folder in {run.parent for run in made.values()}}
    for server in servers.values():
        threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield {"browser": browser, "made": made, "base": {case: f"http://127.0.0.1:{servers[run.parent].server_port}" for case, run in made.items()},
               "api": api.url.removeprefix("http://")}
        browser.close()
    for s in (api, cdn, *sites.values(), *servers.values()):
        s.shutdown()
        s.server_close()


def open_tab(runs: dict[str, Any], case: str, tab: str = "overview", width: int = 1366, height: int = 650) -> Page:
    page = runs["browser"].new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    page.goto(f"{runs['base'][case]}/runs/{runs['made'][case].name}/{tab}")
    return page


def report_of(runs: dict[str, Any], case: str) -> dict[str, Any]:
    return json.loads((runs["made"][case] / "report.json").read_text(encoding="utf-8"))


def answer(page: Page, label: str) -> str:
    return page.inner_text(f".answers div:has(dt:text-is('{label}')) dd")


# ---- the word localhost in a library is not a finding ----

def test_a_clean_docs_page_passes_and_reads_in_order(runs: dict[str, Any]) -> None:
    report = report_of(runs, "docs")
    assert (report["verdict"], report["findings"]) == ("pass", [])
    page = open_tab(runs, "docs")
    parts = [page.locator(s) for s in (".verdict-line .verdict", ".result h2", ".lead-facts", ".lead-scope", ".answers")]
    assert [p.inner_text() for p in parts[:4]] == ["Pass", "No differences found on /docs", "Local 200 · Live 200", "1 route checked · 0 interactions"]
    tops = [p.bounding_box()["y"] for p in parts]
    assert tops == sorted(tops)
    assert answer(page, "Not checked") == "Other pages, signing in, anything behind a click, and whether this page shows the right content."


def test_the_project_row_has_the_newest_result_and_the_old_run_keeps_its_own(runs: dict[str, Any]) -> None:
    page = open_tab(runs, "docs")
    page.goto(f"{runs['base']['docs']}/")
    rows = page.locator(".ledger .row")
    assert rows.count() == 1 and "Pass" in rows.inner_text() and "Fail" not in rows.inner_text()
    assert report_of(runs, "old")["verdict"] == "fail", "a saved run is not rewritten"
    page.goto(f"{runs['base']['old']}/runs/{runs['made']['old'].name}/overview")
    assert page.inner_text(".verdict-line .verdict") == "Fail"
    assert answer(page, "Look first").startswith("Retest this run.") and "environment variable" not in page.inner_text(".result")


def test_the_retest_says_why_the_old_finding_is_not_called_fixed(runs: dict[str, Any]) -> None:
    page = open_tab(runs, "docs", "retest")
    assert page.inner_text(".tab-panel h2") == "1 earlier finding is not verified"
    assert "the older scan counted any mention of localhost" in page.inner_text(".diff-group-not-verified .diff-why")
    assert page.locator(".diff-chip.diff-fixed:not(.diff-none)").count() == 0
    page.click(".lead-facts a")
    assert page.url.endswith(f"/runs/{runs['made']['old'].name}/overview")


# ---- a real endpoint, and a request the browser saw ----

def test_a_configured_localhost_endpoint_still_fails_as_static_evidence(runs: dict[str, Any]) -> None:
    report = report_of(runs, "baked")
    assert report["verdict"] == "fail" and [(f["check_id"], f["severity"]) for f in report["findings"]] == [("localhost_in_bundle", "high")]
    page = open_tab(runs, "baked")
    assert page.inner_text(".result h2") == "Deployed JavaScript is set up to call localhost"
    assert page.inner_text(".result-detail").startswith("Static scan:") and "environment variable" in answer(page, "Look first")
    assert answer(page, "Not known") == "Whether the page uses it. In this run the live page sent no request to localhost."
    page.click(".run-evidence summary")
    assert runs["api"] in page.inner_text(".run-evidence .evidence-list")


def test_a_request_to_localhost_is_reported_as_seen_even_when_it_was_answered(runs: dict[str, Any]) -> None:
    report = report_of(runs, "calls")
    assert report["verdict"] == "fail" and [(f["check_id"], f["severity"]) for f in report["findings"]] == [("live_requests_localhost", "high")]
    page = open_tab(runs, "calls")
    assert page.inner_text(".result h2") == f"Live called {runs['api']}" and "Static scan" not in page.inner_text(".result")
    page.click("text=View request")
    row = page.inner_text(":target")
    assert "/requests#req-" in page.url and "/api" in row and "Not requested" in row and "200" in row


# ---- the same page on every tab and at every width ----

CASES = ["docs", "http500", "crashes", "blocked", "incomplete"]


@pytest.mark.parametrize("case", CASES)
def test_the_result_and_its_first_link_need_no_scrolling(runs: dict[str, Any], case: str) -> None:
    page = open_tab(runs, case)
    link = page.locator(".result .action").or_(page.locator(".run-evidence > summary")).first
    for part in (page.locator(".result h2"), page.locator(".lead-scope"), link):
        box = part.bounding_box()
        assert box and box["y"] + box["height"] <= 650
    if case in ("blocked", "incomplete"):
        assert page.inner_text(".not-pass") == "Not a pass" and answer(page, "Missing").endswith("This is not a pass.")


@pytest.mark.parametrize("width", [1366, 390])
@pytest.mark.parametrize("case", CASES)
def test_the_four_tabs_share_one_frame(runs: dict[str, Any], case: str, width: int) -> None:
    frames = []
    for tab in TABS:
        page = open_tab(runs, case, tab, width)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0, f"{tab} scrolls sideways"
        frames.append(page.evaluate("['h1', '.tabs', '.tab-panel h2'].map(s => document.querySelector(s).getBoundingClientRect()).map(r => [r.left, r.top].map(Math.round))"))
        lefts = page.evaluate("[...document.querySelectorAll('.tab-panel h2, .tab-panel > section > h3, .tab-panel .sheet, .tab-panel .lead-facts')].map(e => Math.round(e.getBoundingClientRect().left))")
        assert set(lefts) == {frames[0][0][0]}, f"{tab}: {lefts}"
        if width == 390 and page.locator("td[data-side]").count():
            labels = page.locator("td[data-side]").evaluate_all("tds => tds.map(t => getComputedStyle(t, '::before').content)")
            assert set(labels) == {'"Local"', '"Live"'}, tab
        page.close()
    assert all(frame == frames[0] for frame in frames), "the header, the tabs and the lead stay where they are"


@pytest.mark.parametrize("tab", TABS)
def test_every_stop_of_the_keyboard_is_visible(runs: dict[str, Any], tab: str) -> None:
    page = open_tab(runs, "http500", tab)
    stops = page.evaluate("[...document.querySelectorAll('a, button, summary, input:not([type=hidden])')].filter(e => e.checkVisibility()).length")
    for _ in range(stops):
        page.keyboard.press("Tab")
        ring = page.evaluate("(() => { const c = getComputedStyle(document.activeElement); return [document.activeElement.textContent.trim().slice(0, 30), c.outlineStyle, parseFloat(c.outlineWidth)]; })()")
        assert ring[1] != "none" and ring[2] >= 2, ring


def test_the_failed_step_shows_its_page_load_in_full(runs: dict[str, Any]) -> None:
    page = open_tab(runs, "http500", "steps", 390)
    record = page.locator("#step-default-live-0 .load > div")
    assert record.first.is_visible()
    tops = record.evaluate_all("rows => rows.map(r => r.getBoundingClientRect()).map(r => [r.left, r.top])")
    assert len({left for left, _ in tops}) == 1 and [t for _, t in tops] == sorted({t for _, t in tops}), "one line per fact, one under the other"
