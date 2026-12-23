"""Run Overview in Chromium: result, comparison and links, built from real fixture runs (real CLI, real servers, no hand-written run data)."""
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
from tests.qa import qa_dir
from tests.test_quick_check_browser import PAGE, Site

pytestmark = pytest.mark.browser

QUERY = "/hotels/?location=Goa&check_in=2027-01-10&check_out=2027-01-12&guests=2"
SHARED = b"<html><body><h1>Hotels</h1><script>const PLACES=1</script><script>const PLACES=2</script></body></html>"
CRASH_PAGE = b"<html><body><h1>ok</h1><script>null.missingField.read()</script></body></html>"
FLOW = 'name: search\nsteps:\n  - goto: /search\n  - click: "#missing"\n  - fill: {selector: "#q", value: rice}\n  - wait_for: "#results"\n'
VARIANTS = """name: product search
variants:
  - {name: rice, values: {page: /search}}
  - {name: wheat flour, values: {page: /wheat}}
steps:
  - goto: "${page}"
  - wait_for: h1
"""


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
    base = {"/": (200, PAGE), "/search": (200, PAGE), "/wheat": (200, PAGE), "/hotels/": (200, SHARED)}
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    dead_url = f"http://127.0.0.1:{dead.getsockname()[1]}"
    dead.close()  # nothing listens here now: a real refused connection
    sites = [serve(Site(dict(base))), serve(Site({**base, "/search": (200, CRASH_PAGE), "/wheat": (500, PAGE), "/hotels/": (500, PAGE)})), serve(Site(dict(base)))]
    local, crash, same = sites
    flaky = FlakySite(["503"]).start()
    flaky_local = FlakySite().start()
    (root / "flow.yaml").write_text(FLOW, encoding="utf-8")
    (root / "variants.yaml").write_text(VARIANTS, encoding="utf-8")
    (root / "two.yaml").write_text(f"local_url: {local.url}\nlive_url: {crash.url}\nflow: variants.yaml\n", encoding="utf-8")
    (root / "localhostage.yaml").write_text(f"local_url: {local.url}\nlive_url: {same.url}\nflow: flow.yaml\n", encoding="utf-8")
    old_cwd, old_delay = os.getcwd(), startup_retry.RETRY_DELAY_S
    os.chdir(root)
    startup_retry.RETRY_DELAY_S = 0.05
    try:
        def check(case: str, *args: str) -> int:
            code = cli.main(["check", "--out", str(out), "--timeout", "3", *args])
            names[case] = newest(out).name
            return code

        assert check("http500", "--local", local.url, "--live", crash.url, "--path", QUERY, "--retry-live-once") == 1
        assert check("variants", "--config", "two.yaml") == 1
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


def open_run(runs: dict, case: str, width: int = 1280, height: int = 900) -> tuple[Page, dict]:
    page = runs["browser"].new_page(viewport={"width": width, "height": height})
    name = runs["names"][case]
    page.goto(f"{runs['base']}/runs/{name}/overview")
    return page, json.loads((runs["out"] / name / "report.json").read_text(encoding="utf-8"))


def recorded_steps(runs: dict, case: str, side: str) -> list[dict]:
    path = runs["out"] / runs["names"][case] / "default" / side / "run.json"
    return json.loads(path.read_text(encoding="utf-8"))["steps"]


def overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def cells(page: Page, row: str) -> list[str]:
    return page.locator(f"{row} td").all_inner_texts()


def follow(page: Page, selector: str) -> str:
    """Click a link; return the id of the element it must land on, after checking the browser really shows it."""
    page.click(selector)
    target = page.evaluate("document.querySelector(':target')?.id")
    assert target, f"{page.url} points at nothing"
    box = page.locator(":target").bounding_box()
    assert box and 0 <= box["y"] < page.viewport_size["height"], f"{target} is off the screen: {box}"
    return target


def check_rows_match_run_data(runs: dict, case: str, page: Page) -> None:
    local, live = recorded_steps(runs, case, "local"), recorded_steps(runs, case, "live")
    for side, steps in (("Local", local), ("Live", live)):
        states = page.locator(f"tr[data-step] td[data-side='{side}']").evaluate_all("tds => tds.map(t => t.dataset.state)")
        assert states[:len(steps)] == ["ok" if s["ok"] else "failed" for s in steps], side
        assert set(states[len(steps):]) <= {"not-run"}, side


# ---- the state of a real deploy: local 200, live 500, live stopped, no retry, browser errors on both sides ----

@pytest.mark.parametrize("width, height", [(1366, 650), (390, 844)])
def test_a_live_500_is_answered_on_the_first_screen_and_links_to_the_exact_step(runs: dict, width: int, height: int) -> None:
    page, _ = open_run(runs, "http500", width, height)
    assert (page.inner_text("h1 .mono"), page.inner_text(".verdict-line .verdict")) == ("/hotels/", "Fail")
    assert page.inner_text(".result h2") == "Live returned HTTP 500"
    assert page.inner_text(".lead-facts") == "Local returned HTTP 200 · Live stopped at step 1"
    for part in (".verdict", ".result h2", ".lead-scope", ".result .action"):
        box = page.locator(part).bounding_box()
        assert box and box["y"] + box["height"] <= height, f"{part} needs scrolling at {width}x{height}"
    assert page.locator(".tab-panel > *").first.get_attribute("class") == "result"
    assert follow(page, "text=View failed step") == "step-default-live-0"
    assert "HTTP 500" in page.inner_text("#step-default-live-0")


def test_a_live_500_keeps_full_urls_in_the_evidence_and_errors_apart(runs: dict) -> None:
    page, report = open_run(runs, "http500")
    check_rows_match_run_data(runs, "http500", page)
    assert "location=Goa" not in page.inner_text(".result") and "location=Goa" not in page.inner_text(".compare")
    page.click(".run-evidence summary")
    evidence = page.inner_text(".run-evidence")
    assert f"{report['config']['live_url']}{QUERY}" in evidence and "2027-01-12" in evidence
    assert recorded_steps(runs, "http500", "live")[0]["responded_at"][:10] in evidence and "Request ID" not in evidence  # it had none
    assert cells(page, "tr:has-text('PLACES')") == ["Logged", "Cannot be compared · stopped at step 1"]
    assert cells(page, "tr:has-text('Failed to load resource')") == ["Not logged", "Logged · about the HTTP 500 at step 1"]
    assert page.locator(".marked").count() == 1 and cells(page, ".marked") == ["HTTP 200", "HTTP 500 · stopped here"]
    assert page.locator(".startup-retry").count() == 0 and "Not retried" in page.inner_text(".what-ran")
    assert follow(page, "tr:has-text('PLACES') a") == "console-default-local"


# ---- live-only failure: HTTP 200 on both sides, the live browser throws ----

def test_a_live_crash_on_http_200_leads_with_the_error_and_links_to_it(runs: dict) -> None:
    page, _ = open_run(runs, "crash")
    check_rows_match_run_data(runs, "crash", page)
    assert [s["status"] for s in recorded_steps(runs, "crash", "live")] == [200]  # the premise: the document loaded
    assert "missingField" in page.inner_text(".result h2") and "Both sides returned HTTP 200" in page.inner_text(".lead-facts")
    assert cells(page, "tr[data-step='1']") == ["HTTP 200", "HTTP 200"] and cells(page, ".marked") == ["Not logged", "Logged"]
    target = follow(page, "text=View live console")
    assert target == "console-default-live" and "missingField" in page.inner_text(f"#{target}")


# ---- two variants, one broken ----

def test_a_finding_names_its_variant_and_marks_only_that_one(runs: dict) -> None:
    page, _ = open_run(runs, "variants")
    assert page.inner_text(".result h2") == "Live returned HTTP 500 for /wheat"
    assert page.inner_text(".lead-facts") == "Variant wheat flour · Local returned HTTP 200 · Live stopped at step 1 · Step 2 did not run on live"
    assert page.locator("tbody[data-variant='wheat flour'] .marked").count() == 1 == page.locator(".marked").count()
    assert cells(page, "tbody[data-variant='wheat flour'] tr[data-step='2']") == ["Passed", "Not run · stopped at step 1"]
    assert follow(page, "text=View failed step") == "step-wheat flour-live-0"
    page.go_back()
    page.click("text=Go to live console errors")  # the other finding: only the first variant's page crashed
    assert page.url.endswith("/steps#console-rice-live")


# ---- pass, blocked, incomplete, recovered ----

def test_scoped_pass_marks_no_row_and_says_what_it_covered(runs: dict) -> None:
    page, report = open_run(runs, "pass")
    assert report["verdict"] == "pass" and report["findings"] == []
    assert page.locator(".marked, .result .action").count() == 0
    assert page.inner_text(".result h2") == "No differences found on /"
    assert page.inner_text(".lead-facts") == "Local 200 · Live 200" and page.inner_text(".lead-scope") == "1 route checked · 0 interactions"
    assert page.locator(".compare").count() == 0, "a table that repeats two equal statuses is left out"
    page.click(".run-evidence summary")
    assert "Other routes and flows were outside this run." in page.inner_text(".what-ran .scope")


def test_blocked_run_names_the_unopened_side_and_does_not_look_like_a_pass(runs: dict) -> None:
    page, _ = open_run(runs, "blocked")
    check_rows_match_run_data(runs, "blocked", page)
    verdict = page.locator(".verdict-line .verdict")
    assert verdict.inner_text() == "Blocked" and "Not a pass" in page.inner_text(".not-pass")
    assert verdict.evaluate("e => getComputedStyle(e).borderTopStyle") == "dashed"
    assert page.inner_text(".result h2") == "Local did not open: connection refused"
    assert page.inner_text(".lead-facts") == "Live returned HTTP 200 · Nothing was compared"
    assert follow(page, "text=View failed step") == "step-default-local-0"
    assert "Did not open" in page.inner_text("#step-default-local-0") and "ERR_CONNECTION_REFUSED" in page.inner_text("#step-default-local-0")


def test_incomplete_run_labels_the_steps_that_were_never_reached(runs: dict) -> None:
    page, _ = open_run(runs, "incomplete")
    assert page.inner_text(".result h2") == "Both sides stopped at step 2: click #missing"
    assert page.inner_text(".lead-facts") == "Steps 3–4 did not run on either side"
    assert cells(page, "tr[data-step='3']") == ["Not run · stopped at step 2"] * 2
    assert page.inner_text("tr[data-step='3'] th") == "Steps 3–4", "neither side recorded them, so they share a row"
    page.click(".run-evidence summary")
    assert "steps 3-4 not run on local or live" in page.inner_text(".what-ran .scope")
    # an unreached step has no record; the link goes to the step the live side stopped at
    assert follow(page, "tr[data-step='3'] td[data-side='Live'] a") == "step-default-live-1"
    assert page.inner_text("#step-default-live-1").startswith("Failed") and "click #missing" in page.inner_text(".step-failed th")


def test_recovered_retry_shows_both_attempts_and_keeps_the_failing_verdict(runs: dict) -> None:
    page, report = open_run(runs, "recovered")
    check_rows_match_run_data(runs, "recovered", page)
    assert report["verdict"] == "fail" and report["startup_retry"]["variants"][0]["result"] == "recovered"
    assert page.inner_text(".verdict-line .verdict") == "Fail"
    assert page.inner_text(".result h2") == "Live returned HTTP 503 on its first load"
    attempts = page.locator(".startup-attempts li").all_inner_texts()
    assert len(attempts) == 2 and attempts[0].startswith("Attempt 1: HTTP 503") and attempts[1].startswith("Attempt 2: HTTP 200")
    assert "Recovered on retry. The verdict stays Fail" in page.inner_text(".startup-retry")
    assert cells(page, ".marked") == ["HTTP 200", "HTTP 200 · on the retry"]
    target = follow(page, "text=View failed request")
    assert target.startswith("req-") and "503" in page.inner_text(f"#{target}")


# ---- layout and screenshots ----

@pytest.mark.parametrize("case", ["http500", "variants", "crash", "pass", "blocked", "incomplete", "recovered"])
@pytest.mark.parametrize("width", [1366, 390])
def test_no_sideways_scroll_one_left_edge_and_screenshots(runs: dict, case: str, width: int) -> None:
    page, _ = open_run(runs, case, width)
    edges = page.evaluate("['h1', '.tabs', '.result h2', '.lead-scope', '.compare', '.answers'].map(s => document.querySelector(s)).filter(e => e).map(e => Math.round(e.getBoundingClientRect().left))")
    assert len(set(edges)) == 1, f"{case}: the blocks start at {edges}"
    assert len(edges) >= 5
    page.locator(".run-evidence").evaluate("e => e.open = true")
    assert overflow(page) <= 0, f"{case} scrolls sideways at {width}px with its evidence open"
    if width == 390 and case != "pass":
        first = page.locator(".compare tr[data-step] >> nth=0").locator("th, td")
        assert [first.nth(i).bounding_box()["y"] for i in range(3)] == sorted(first.nth(i).bounding_box()["y"] for i in range(3))
        assert page.evaluate("getComputedStyle(document.querySelector('.compare td[data-side]'), '::before').content") == '"Local"'
    page.screenshot(path=str(qa_dir("overview") / f"overview-{case}-{width}.png"), full_page=True)


def test_focus_is_visible_on_every_stop_of_the_overview(runs: dict) -> None:
    page, _ = open_run(runs, "http500")
    seen = []
    for _ in range(17):
        page.keyboard.press("Tab")
        seen.append(page.evaluate("(() => { const e = document.activeElement, c = getComputedStyle(e); return [e.textContent.trim().slice(0, 20), c.outlineStyle !== 'none' && parseFloat(c.outlineWidth) >= 2]; })()"))
    assert all(ring for _, ring in seen), seen
    names = [n for n, _ in seen]
    assert names.index("Overview") < names.index("View failed step") < names.index("HTTP 500")
