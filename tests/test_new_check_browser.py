"""The New Check page in Chromium: submit against fixture apps, visible keyboard focus, no sideways scroll."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Page

from tests.test_dashboard_browser import env, run_form  # noqa: F401  (env is a fixture)

pytestmark = pytest.mark.browser

QA_DIR = Path(__file__).resolve().parent.parent / "runs" / "qa-p10-t1"  # runs/ is gitignored
FORM_FIELDS = ("local", "live", "path", "timeout")


def overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def test_fixture_submission_starts_a_run_and_reaches_its_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    run_form(page, env["dash"], env["local"], env["live"])  # /search is 200 locally and 500 on the fixture live side
    assert page.url.endswith("/overview")
    assert page.inner_text("h1") == "Live behaves differently from local."
    assert env["errors"] == []


@pytest.mark.parametrize("width, height", [(1280, 800), (390, 844)])
def test_form_has_no_sideways_scroll_and_stays_in_view(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    assert overflow(page) <= 0, f"scrolls sideways at {width}px"
    for selector in ("#local", "#live", "#path", "#timeout", "button:has-text('Run comparison')"):
        box = page.locator(selector).bounding_box()
        assert box and 0 <= box["x"] and box["x"] + box["width"] <= width, f"{selector} leaves the {width}px viewport"
        assert box["y"] + box["height"] <= height, f"{selector} is below the fold at {width}x{height}"


def test_form_comes_before_the_illustration_on_mobile_and_beside_it_on_desktop(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{env['dash']}/")
    assert page.locator("#local").bounding_box()["y"] < page.locator(".plate").bounding_box()["y"]
    page.set_viewport_size({"width": 1280, "height": 800})
    form, plate = page.locator(".check-form").bounding_box(), page.locator(".plate").bounding_box()
    assert plate["x"] >= form["x"] + form["width"]


def test_illustration_is_labelled_illustrative_and_shows_no_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    assert "Illustrative" in page.inner_text(".plate figcaption")
    assert "ILLUSTRATIVE" in page.text_content(".plate svg")
    text = page.inner_text(".plate").lower()
    for word in ("pass", "fail", "blocked", "finding", "http"):
        assert word not in text


def test_keyboard_focus_is_visible_on_every_form_control(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    wanted = [*FORM_FIELDS, "submit"]
    seen: dict[str, dict] = {}
    for _ in range(20):
        page.keyboard.press("Tab")
        info = page.evaluate("""() => { const e = document.activeElement, s = getComputedStyle(e);
            return {id: e.id || (e.type === 'submit' ? 'submit' : ''), style: s.outlineStyle, width: parseFloat(s.outlineWidth)}; }""")
        if info["id"] in wanted:
            seen[info["id"]] = info
    assert sorted(seen) == sorted(wanted)
    for name, info in seen.items():
        assert info["style"] != "none" and info["width"] >= 2, f"{name} shows no focus outline: {info}"


def test_qa_screenshots_of_the_page_with_a_fixture_run(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    run_form(page, env["dash"], env["local"], env["live"])  # a real fixture run so "Recent runs" is not empty
    QA_DIR.mkdir(parents=True, exist_ok=True)
    for name, width, height in (("desktop", 1280, 800), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{env['dash']}/")
        page.screenshot(path=str(QA_DIR / f"new-check-{name}.png"), full_page=True)
        assert overflow(page) <= 0
