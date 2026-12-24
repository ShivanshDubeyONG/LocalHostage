"""New check on small windows, what its fields accept, and starting again from an earlier run. Local fixtures only."""
from __future__ import annotations

import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.test_dashboard_browser import COMPARED, env  # noqa: F401  (env is a fixture)
from tests.test_dashboard_history import write
from tests.test_new_check_browser import overflow, words

pytestmark = pytest.mark.browser

SHOP = {"local_url": "http://localhost:5173", "live_url": "https://shop.example"}


def bottom(page: Page, selector: str) -> float:
    box = page.locator(selector).bounding_box()
    assert box is not None
    return box["y"] + box["height"]


@pytest.mark.parametrize("width, height", [(1366, 650), (1280, 600), (1024, 600), (1536, 730)])
def test_form_and_button_are_on_the_first_screen_of_a_short_laptop(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    first = bottom(page, ".run-button"), bottom(page, ".check-form")
    assert max(first) <= height - 16, "the whole form, with a little air under it"
    local, hostage = words(page)
    assert (bottom(page, ".run-button"), bottom(page, ".check-form")) == first, "the entrance does not move it"
    assert hostage["x"] > local["x"] and hostage["y"] > local["y"], "still LOCAL with HOSTAGE stepped in under it"
    assert hostage["y"] + hostage["height"] < page.locator(".check-form").bounding_box()["y"]
    head = page.locator("h1").bounding_box()
    if width > 992:
        assert head["y"] >= local["y"] + local["height"] and head["x"] + head["width"] <= hostage["x"], "the heading has the step to itself"
    assert overflow(page) <= 0


@pytest.mark.parametrize("width, height", [(1366, 650), (1280, 600), (1250, 800), (900, 1000), (390, 844)])
def test_run_comparison_and_its_arrow_share_one_line(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    measure = """() => { const face = document.querySelector('.run-face'), arrow = document.querySelector('.run-arrow').getBoundingClientRect(), r = document.createRange();
        r.selectNodeContents(face.firstChild); const text = r.getBoundingClientRect(), box = face.getBoundingClientRect();
        return [r.getClientRects().length, Math.abs(text.y + text.height / 2 - arrow.y - arrow.height / 2), text.x - box.x, box.right - arrow.right]; }"""
    lines, off, before, after = page.evaluate(measure)
    assert lines == 1 and off <= 2 and min(before, after) >= 20, "room on both sides with the font of this machine"
    page.add_style_tag(content=".run-face { font-family: Verdana, 'DejaVu Sans', sans-serif !important; }")  # a much wider font than Segoe UI
    lines, off, before, after = page.evaluate(measure)
    assert lines == 1 and off <= 2 and min(before, after) >= 0


def test_examples_cannot_be_taken_for_values(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    assert [page.get_attribute(f, "placeholder") for f in ("#local", "#live", "#path")] == ["e.g. localhost:5173", "e.g. my-app.example.com", "e.g. /search"]
    fonts, ratio = page.evaluate("""() => { const e = document.querySelector('#local'), own = getComputedStyle(e), hint = getComputedStyle(e, '::placeholder');
        const lum = c => c.match(/[\\d.]+/g).slice(0, 3).map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
        const [hi, lo] = [lum(own.backgroundColor), lum(hint.color)]; return [[own.fontFamily, hint.fontFamily], (hi + 0.05) / (lo + 0.05)]; }""")
    assert fonts[0] != fonts[1] and ratio >= 4.5
    for field, label in (("#local", "Local URL"), ("#live", "Live URL"), ("#path", "Route"), ("#timeout", "Timeout (s)")):
        page.fill(field, "5" if field == "#timeout" else "localhost:1")
        assert page.get_by_label(label, exact=True).get_attribute("id") == field[1:] and page.locator(f"label[for={field[1:]}]").is_visible(), "a label stays when there is a value"


def test_bare_hosts_run_and_the_run_shows_the_full_targets(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    page.fill("#local", f"  {env['local'].removeprefix('http://')} ")
    page.fill("#live", env["live"].removeprefix("http://"))
    page.click(".run-button")
    page.wait_for_url(re.compile(r"/jobs/|/overview$"))
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.locator(".run-host .mono").all_inner_texts() == [env[side].removeprefix("http://") for side in ("local", "live")]
    page.click(".run-evidence summary")
    assert page.locator(".what-ran .url").all_inner_texts() == [env["local"], env["live"]]
    assert page.inner_text(".verdict-line .verdict") == "Pass" and env["errors"] == []


@pytest.mark.parametrize("width, height", [(1280, 600), (390, 844)])
def test_a_wrong_field_says_so_in_its_own_cell_and_has_the_focus(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    page.fill("#local", "localhost:5173")
    page.fill("#live", "myserver:3000")
    page.fill("#path", "search?q=1")
    page.click(".run-button")
    message = page.locator("#live-wrong")
    expect(message).to_contain_text("Add http:// or https:// in front")
    assert page.evaluate("document.activeElement.id") == "live" and page.get_attribute("#live", "aria-describedby") == "live-wrong"
    cell, text = page.locator(".field-live").bounding_box(), message.bounding_box()
    assert cell["x"] <= text["x"] and text["x"] + text["width"] <= cell["x"] + cell["width"] and text["y"] >= bottom(page, "#live") - 1
    assert float(page.locator(".field-live").evaluate("e => parseFloat(getComputedStyle(e).outlineWidth)")) >= 2, "the ring goes around the whole cell"
    assert page.locator("#local-wrong").count() == 0 and page.input_value("#local") == "localhost:5173"
    assert page.locator(".page-enters").count() == 0 and page.evaluate("document.querySelector('.art-loose').getAnimations().length") == 0
    assert bottom(page, ".run-button") <= height and overflow(page) <= 0
    page.fill("#live", "")
    page.click(".run-button")
    assert page.evaluate("document.querySelector('#live').validity.valueMissing"), "an empty field is still held back by the browser"


def test_use_targets_fills_the_form_and_waits(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    write(tmp_path / "runs", "20260103-100000", verdict="blocked", status="blocked", config={"local_url": env["local"], "live_url": env["live"]}, quick_check={"path": "/search"})
    write(tmp_path / "runs", "20260102-100000", verdict="pass", config=SHOP, scope={"flow": "checkout"})
    page.goto(f"{env['dash']}/history")
    use = page.get_by_role("link", name="Use targets")
    assert use.count() == 1, "a flow has steps, so it is only retested"
    page.locator(".row-title").first.focus()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.textContent").startswith("See its steps"), "the row, then the links in it"
    page.keyboard.press("Tab")
    assert use.evaluate("e => e === document.activeElement && parseFloat(getComputedStyle(e).outlineWidth) >= 2")
    page.keyboard.press("Enter")
    page.wait_for_url("**/?from=20260103-100000")
    assert [page.input_value(f) for f in ("#local", "#live", "#path")] == [env["local"], env["live"], "/search"]
    assert "Nothing has started yet" in page.inner_text(".run-note") and env["server"].jobs.jobs == {}
    assert page.locator(".page-enters").count() == 0
    page.click(".run-button")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.inner_text(".result h2") == "Live returned HTTP 500"


def test_a_live_side_that_never_answers_is_named_in_the_list(env: dict) -> None:  # noqa: F811
    class Slow(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            time.sleep(4)

        def log_message(self, *args: object) -> None:
            pass
    slow = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    slow.daemon_threads = True
    threading.Thread(target=slow.serve_forever, daemon=True).start()
    page: Page = env["page"]
    try:
        for _ in range(2):
            page.goto(f"{env['dash']}/")
            page.fill("#local", env["local"])
            page.fill("#live", f"127.0.0.1:{slow.server_port}")
            page.fill("#timeout", "1")
            page.click(".run-button")
            page.wait_for_url("**/overview", timeout=COMPARED)
        assert page.inner_text(".result h2") == "Live did not open: timed out"
        page.goto(f"{env['dash']}/")
        assert page.locator(".runs .row-result").all_inner_texts() == ["Live did not open"], "the same check twice is one row here"
        page.goto(f"{env['dash']}/history")
        assert page.locator(".runs .row-result").all_inner_texts() == ["Live did not open"] * 2 and page.locator(".runs .row-detail").all_inner_texts() == ["Timed out"] * 2
        rows = [r.inner_text() for r in page.locator(".runs .row").all()]
        assert len(set(rows)) == 2, "two runs of the same check can be told apart"
    finally:
        slow.shutdown()
        slow.server_close()
