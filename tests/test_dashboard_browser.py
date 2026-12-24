"""The dashboard in Chromium: run a real comparison from the form, follow a finding, retest, keyboard and narrow screens."""
from __future__ import annotations

import json
import shutil
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from localhostage.dashboard.server import DashboardServer

COMPARED = 120_000  # ms. A comparison takes seconds, but four times as long when six test processes run at once

pytestmark = pytest.mark.browser

REPO = Path(__file__).resolve().parent.parent
PAGE = b"<html><body><h1>Search</h1></body></html>"


def site(state: dict[str, int]) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            status = state.get(self.path.split("?")[0], 404)
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def env(tmp_path: Path) -> Iterator[dict]:
    live_state = {"/search": 500, "/": 200}
    local, live = site({"/search": 200, "/": 200}), site(live_state)
    dash = DashboardServer(tmp_path / "runs", tmp_path, 0)
    (tmp_path / "runs").mkdir()
    threading.Thread(target=dash.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        yield {
            "page": page, "errors": errors, "server": dash, "live_state": live_state,
            "dash": f"http://127.0.0.1:{dash.server_port}",
            "local": f"http://127.0.0.1:{local.server_address[1]}",
            "live": f"http://127.0.0.1:{live.server_address[1]}",
        }
        browser.close()
    for s in (local, live, dash):
        s.shutdown()
        s.server_close()


def run_form(page: Page, dash: str, local: str, live: str, path: str = "/search") -> None:
    page.goto(f"{dash}/")
    page.fill("#local", local)
    page.fill("#live", live)
    page.fill("#path", path)
    page.fill("#timeout", "5")
    page.click("text=Run comparison")
    page.wait_for_url("**/overview", timeout=COMPARED)


def test_quick_check_from_the_form_then_follow_the_finding_and_retest(env: dict) -> None:
    page: Page = env["page"]
    run_form(page, env["dash"], env["local"], env["live"])
    assert (page.inner_text("h1 .mono"), page.inner_text(".result h2")) == ("/search", "Live returned HTTP 500")
    assert page.inner_text(".lead-facts") == "Local returned HTTP 200 · Live stopped at step 1"
    assert "GET /search" in page.inner_text(".answers div:has(dt:text-is('Look first')) dd")
    assert page.locator("tr[data-step='1'] td").all_inner_texts() == ["HTTP 200", "HTTP 500 · stopped here"]

    page.click("text=View failed step")
    assert "/steps#step-default-live-0" in page.url
    assert "HTTP 500" in page.inner_text("#step-default-live-0")

    page.click("nav.tabs >> text=Requests")
    assert "/search" in page.inner_text("table.lane-table")

    env["live_state"]["/search"] = 200  # the fix is deployed
    page.click("nav.tabs >> text=Retest")
    page.click("button:has-text('Retest')")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.inner_text(".result h2") == "No differences found on /search"
    assert page.inner_text(".lead-scope") == "1 route checked · 0 interactions"
    page.click("nav.tabs >> text=Retest")
    diff = page.inner_text("main")
    assert "Fixed (1)" in diff and "document_http_error" in diff
    assert env["errors"] == []


def test_unreachable_local_shows_blocked_not_pass(env: dict) -> None:
    page: Page = env["page"]
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead = f"http://127.0.0.1:{s.getsockname()[1]}"
    s.close()
    run_form(page, env["dash"], dead, env["live"])
    assert page.inner_text(".verdict-line .verdict").lower() == "blocked"
    assert "Not a pass" in page.inner_text(".not-pass")
    assert page.inner_text(".result h2") == "Local did not open: connection refused"
    page.click(".run-evidence summary")
    assert "net::ERR_CONNECTION_REFUSED" in page.inner_text(".run-evidence")
    page.goto(f"{env['dash']}/history")
    row = page.inner_text(".runs")
    assert "Blocked" in row and "Local did not open" in row and "Connection refused" in row and "pass" not in row.lower()


def test_keyboard_order_reaches_the_form_and_submits_with_enter(env: dict) -> None:
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") == "skip"
    focused = []
    for _ in range(12):
        page.keyboard.press("Tab")
        focused.append(page.evaluate("document.activeElement.id || document.activeElement.textContent.trim()"))
    order = [f for f in focused if f in ("local", "live", "path", "timeout", "Run comparison")]
    assert order == ["local", "live", "path", "timeout", "Run comparison"]
    page.focus("#local")
    page.keyboard.type(env["local"])
    page.focus("#live")
    page.keyboard.type(env["live"])
    page.keyboard.press("Enter")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.inner_text(".result h2") == "No differences found on /"  # "/" is 200 on both
    assert page.inner_text(".lead-facts") == "Local 200 · Live 200"


def test_narrow_screen_has_no_sideways_scroll(env: dict) -> None:
    page: Page = env["page"]
    page.set_viewport_size({"width": 360, "height": 740})
    run_form(page, env["dash"], env["local"], env["live"])
    run = page.url
    for path in ("/", "/history", "/demos", run, *(run.replace("overview", t) for t in ("requests", "steps", "retest"))):
        page.goto(path if path.startswith("http") else f"{env['dash']}{path}")
        wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert wide <= 1, f"{path} scrolls sideways by {wide}px"


def test_new_check_form_and_button_are_above_the_fold(env: dict) -> None:
    page: Page = env["page"]
    for width, height in ((1280, 720), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{env['dash']}/")
        for selector in ("#local", "#live", "#path", "button:has-text('Run comparison')"):
            box = page.locator(selector).bounding_box()
            assert box and box["y"] + box["height"] <= height, f"{selector} is below the fold at {width}x{height}"


def test_incomplete_saved_flow_is_marked_not_a_pass(env: dict, tmp_path: Path) -> None:
    shutil.copy(REPO / "localhostage.example.yaml", tmp_path)  # sorts first, and must not be offered or run
    # labelled fixture: a saved flow whose selector exists on neither side, so the flow itself is wrong
    (tmp_path / "broken.flow.yaml").write_text(
        "name: fixture flow with a wrong selector\nsteps:\n  - goto: /search\n  - wait_for: '#no-such-element'\n", encoding="utf-8")
    (tmp_path / "localhostage.wrong.yaml").write_text(
        f"local_url: {env['local']}\nlive_url: {env['local']}\nflow: broken.flow.yaml\n", encoding="utf-8")
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    assert page.locator(".saved-list .row").count() == 1
    page.click(".row-more summary")
    page.fill("#timeout-0", "2")
    page.click("button:has-text('Run Fixture flow with a wrong selector')")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.inner_text(".verdict-line .verdict").lower() == "incomplete"
    assert "Not a pass" in page.inner_text(".not-pass") and page.inner_text(".result h2") == "Both sides stopped at step 2: wait_for #no-such-element"
    assert "run-state-incomplete" in page.get_attribute(".run-head", "class")
    assert page.locator("td[data-side='Live'][data-state='failed'] a").count() == 1
    config = json.loads((tmp_path / "runs" / page.url.split("/")[-2] / "report.json").read_text(encoding="utf-8"))["config"]
    assert (config["live_url"], Path(config["flow"]).name) == (env["local"], "broken.flow.yaml"), "Run used the config of its own row"


def test_tabs_by_keyboard_deep_links_and_the_summary_download(env: dict) -> None:
    page: Page = env["page"]
    run_form(page, env["dash"], env["local"], env["live"])
    overview = page.url
    page.focus("nav.tabs a[aria-current='page']")
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    page.wait_for_url("**/requests")
    assert page.get_attribute("nav.tabs a[aria-current='page']", "href").endswith("/requests")
    assert page.locator("nav.tabs .tab-mark").count() == 1  # the active tab is marked by more than its text colour
    assert page.locator("nav.tabs a[aria-current='page'] .tab-mark").bounding_box()["height"] >= 20
    row = page.get_attribute("table.req-table tbody tr", "id")
    page.goto(f"{overview.replace('overview', 'requests')}#{row}")
    assert page.evaluate("document.querySelector(':target').id") == row
    page.goto(overview)
    with page.expect_download() as info:
        page.click("text=Download shareable summary")
    download = info.value
    assert download.suggested_filename.startswith("localhostage-summary-")
    text = Path(download.path()).read_text(encoding="utf-8")
    assert '"verdict": "fail"' in text and env["live"] not in text and "/search" not in text
    assert env["errors"] == []
