"""The answers on a run's page in Chromium, for real fixture runs: a form, a script that crashes, a wrong API host, a 500 and a pass."""
from __future__ import annotations

import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from localhostage import cli
from localhostage.dashboard.server import DashboardServer
from localhostage.runs import list_run_dirs
from tests.qa import qa_dir

pytestmark = pytest.mark.browser

REQUEST_ID = "req-7f3a91c2"
SEARCH = """<html><body><h1>Search</h1><input id="q"><button id="go">Go</button><p id="results"></p><script src="/app.js"></script></body></html>"""
FORM = """<html><body><h1>Book</h1><form method="post" action="/book/"><input id="q"><button id="go">Book</button></form></body></html>"""
TWICE = "<html><body><h1>Hotels</h1><script>const PLACES=1</script><script>const PLACES=2</script></body></html>"
WORKS = "document.getElementById('go').onclick = () => { document.getElementById('results').textContent = 'rice' }"
CRASHES = "document.getElementById('go').onclick = () => { null.price.total() }"
CALLS = "document.getElementById('go').onclick = () => fetch('%s/api/search').then(r => r.json()).then(() => { document.getElementById('results').textContent = 'rice' })"
FLOW = """name: product search
steps:
  - goto: /search
  - fill: {selector: "#q", value: rice}
  - click: "#go"
  - wait_for: "#results:not(:empty)"
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        site: Site = self.server  # type: ignore[assignment]
        status, text = site.pages.get(self.path.split("?")[0], (404, "not found"))
        self.send_response(status)
        self.send_header("Content-Type", "text/javascript" if self.path.endswith(".js") else "application/json" if "/api/" in self.path else "text/html")
        self.send_header("Content-Length", str(len(text.encode())))
        self.send_header("X-Request-ID", REQUEST_ID)
        if site.cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(text.encode())

    do_POST = do_GET


class Site(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, pages: dict[str, tuple[int, str]], cors: bool = True) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.pages, self.cors, self.host = {"/": (200, SEARCH), **pages}, cors, f"127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, daemon=True).start()


def shop(script: str, **more: tuple[int, str]) -> Site:
    return Site({"/search": (200, SEARCH), "/app.js": (200, script), **more})


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    root = tmp_path_factory.mktemp("answers")
    out, names = root / "runs", {}
    api, old_api = Site({"/api/search": (200, "[]")}), Site({"/api/search": (200, "[]")}, cors=False)
    booked = "<html><body><p id='results'>Booked</p></body></html>"
    cases = {
        "crash": (shop(WORKS), shop(CRASHES), 1),
        "wrong-host": (shop(CALLS % f"http://{api.host}"), shop(CALLS % f"http://{old_api.host}"), 1),
        "form": (Site({"/search": (200, FORM), "/book/": (200, booked)}), Site({"/search": (200, FORM), "/book/": (500, "<h1>Server Error</h1>")}), 1),
        "http500": (Site({"/search": (200, TWICE)}), Site({"/search": (500, "<h1>Server Error</h1>")}), 1),
        "pass": (shop(WORKS), shop(WORKS), 0),
    }
    old_cwd = os.getcwd()
    os.chdir(root)
    try:
        Path("flow.yaml").write_text(FLOW, encoding="utf-8")
        for case, (local, live, expected) in cases.items():
            urls = f"local_url: http://{local.host}\nlive_url: http://{live.host}\n"
            Path("check.yaml").write_text(f"{urls}flow: flow.yaml\nexpected_api_host: {api.host}\n", encoding="utf-8")
            by_route = ["--local", f"http://{local.host}", "--live", f"http://{live.host}", "--path", "/search?location=Goa"]
            assert cli.main(["check", "--out", str(out), "--timeout", "2", *(by_route if case in ("http500", "pass") else ["--config", "check.yaml"])]) == expected, case
            names[case] = list_run_dirs(out)[-1].name
    finally:
        os.chdir(old_cwd)
    dash = DashboardServer(out, root, 0)
    threading.Thread(target=dash.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield {"browser": browser, "base": f"http://127.0.0.1:{dash.server_port}", "names": names, "out": out, "hosts": (api.host, old_api.host)}
        browser.close()
    for s in (api, old_api, dash, *(site for case in cases.values() for site in case[:2])):
        s.shutdown()
        s.server_close()


def open_tab(runs: dict, case: str, tab: str = "overview", width: int = 1366, height: int = 650) -> Page:
    page = runs["browser"].new_page(viewport={"width": width, "height": height})
    page.goto(f"{runs['base']}/runs/{runs['names'][case]}/{tab}")
    return page


def answer(page: Page, label: str) -> str:
    return page.inner_text(f".answers div:has(dt:text-is('{label}')) dd")


def every_link_lands(page: Page) -> int:
    """Follow every evidence link of this page; each must bring its own record on screen."""
    start = page.url.split("#")[0]
    hrefs = page.locator(".result a, .compare a, .finding a, .failed-steps a").evaluate_all("as => as.filter(a => a.checkVisibility()).map(a => a.getAttribute('href'))")
    for href in dict.fromkeys(h for h in hrefs if "#" in h):
        page.goto(start)
        page.locator(f"a[href='{href}']").first.click()
        assert page.evaluate("document.querySelector(':target')?.id") == href.split("#", 1)[1], href
        box = page.locator(":target").bounding_box()
        assert box and 0 <= box["y"] < page.viewport_size["height"], f"{href} is off the screen: {box}"
    return len(hrefs)


@pytest.mark.parametrize("width, height", [(1366, 650), (390, 844)])
def test_a_500_is_answered_before_any_scrolling(runs: dict, width: int, height: int) -> None:
    page = open_tab(runs, "http500", width=width, height=height)
    assert page.inner_text(".result h2") == "Live returned HTTP 500"
    look = answer(page, "Look first")
    assert re.fullmatch(rf"Open the live server's logs at \d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d UTC and find GET /search, request ID {REQUEST_ID}\.", look), look
    assert "location=Goa" not in page.inner_text(".result")
    last = page.locator(".answers dd").last.bounding_box()
    assert last and last["y"] + last["height"] <= height, "all the answers fit on the first screen"
    assert page.locator(".answers a").get_attribute("href") == "retest"


def test_the_steps_page_gives_each_side_its_own_record(runs: dict) -> None:
    page = open_tab(runs, "http500", "steps")
    first = page.locator(".failed-steps li")
    assert first.count() == 1 and first.inner_text().startswith("Live step 1 goto /search") and "HTTP 500" in first.inner_text()
    full_url = "/search?location=Goa"
    assert [page.locator(f"#step-default-{side}-0 .url:has-text('{full_url}')").count() for side in ("local", "live")] == [1, 1]
    assert page.locator("main").inner_text().count(full_url) == 2, "once per side"
    local, live = (page.inner_text(f"#console-default-{side} li") for side in ("local", "live"))
    assert "PLACES" in local and "Cannot be compared. Live stopped at step 1 (HTTP 500)" in local and "does not explain the live error" in local
    assert "Same event. This message is about the HTTP 500 at step 1." in live
    assert page.locator("figure.shot").evaluate_all("fs => fs.map(f => f.id)") == ["shot-default-local-final", "shot-default-live-failure", "shot-default-live-final"]
    assert every_link_lands(page) == 1


def test_a_crash_on_a_200_leads_to_the_step_without_a_result(runs: dict) -> None:
    page = open_tab(runs, "crash")
    assert "reading 'price'" in page.inner_text(".result h2")
    assert "Both sides returned HTTP 200 · Live stopped at step 4, before #results:not(:empty) appeared" in page.inner_text(".lead-facts")
    assert answer(page, "Look first").startswith("Repeat steps 1–4 on live")
    assert "HTTP 200 alone is not enough" in answer(page, "Verify the fix")
    assert every_link_lands(page) >= 3


def test_a_wrong_api_host_is_named_with_the_file_that_holds_it(runs: dict) -> None:
    right, wrong = runs["hosts"]
    page = open_tab(runs, "wrong-host")
    assert page.inner_text(".result h2") == f"Live called {wrong}, not {right}"
    assert "The browser blocked the answer (CORS)" in page.inner_text(".lead-facts")
    assert answer(page, "Look first") == f"Set the frontend's API URL to {right} for the live build, then rebuild and redeploy. {wrong} is written in /app.js."
    assert f"send GET /api/search to {right}" in answer(page, "Verify the fix")
    assert "cors_blocked" in page.inner_text("main"), "the blocked answer is still listed"
    assert every_link_lands(page) >= 2


def test_a_form_that_failed_is_named_instead_of_the_wait_after_it(runs: dict) -> None:
    page = open_tab(runs, "form")
    assert page.inner_text(".result h2") == "Live returned HTTP 500 for POST /book/"
    assert "find POST /book/ after" in answer(page, "Look first")
    page.click("text=View failed request")
    assert "/book/" in page.inner_text(":target") and "500" in page.inner_text(":target")


def test_a_route_only_pass_names_what_is_left(runs: dict) -> None:
    page = open_tab(runs, "pass")
    assert "signing in, anything behind a click" in answer(page, "Not checked") and page.locator(".answers dt").count() == 1
    page = open_tab(runs, "pass", "steps")
    assert page.inner_text(".tab-panel h2") == "The step completed on both sides" and page.locator(".failed-steps").count() == 0


def test_the_shareable_summary_has_none_of_the_log_details(runs: dict) -> None:
    for case, name in runs["names"].items():
        reply = runs["browser"].new_page().request.get(f"{runs['base']}/runs/{name}/summary.json")
        text = reply.text()
        assert reply.ok and json.loads(text)["verdict"], case
        assert not [word for word in (REQUEST_ID, "127.0.0.1", "/search", "/book/", "Goa", "logs", "price") if word in text], case


@pytest.mark.parametrize("width", [1366, 390])
@pytest.mark.parametrize("case", ["http500", "crash", "wrong-host", "form", "pass"])
def test_steps_page_fits_and_screenshots(runs: dict, case: str, width: int) -> None:
    page = open_tab(runs, case, "steps", width)
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
    if width == 390:
        sides = page.locator(".step-table tbody tr >> nth=0").locator("td")
        assert sides.nth(0).bounding_box()["y"] < sides.nth(1).bounding_box()["y"], "the sides stack instead of squeezing"
    page.screenshot(path=str(qa_dir("answers") / f"steps-{case}-{width}.png"), full_page=True)
