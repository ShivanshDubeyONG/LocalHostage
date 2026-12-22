"""Rows in Chromium: verdicts stay readable whatever the row is called, columns line up, and only controls act."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Locator, Page, sync_playwright

from localhostage.dashboard.server import DashboardServer
from tests.test_dashboard_history import HIGH, write
from tests.test_saved_flows import add_flow

pytestmark = pytest.mark.browser

WIDTHS = [1440, 1280, 390]
SHOP = {"live_url": "https://shop.example"}
LONG_ROUTE = "/collections/winter-2026/womens-outerwear/waterproof-insulated-jackets?sort=price-ascending&size=medium&colour=forest-green"
LONG_FLOW = "cart total after removing the last discounted item and going back to the product list"


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    root = tmp_path_factory.mktemp("rows")
    out = root / "runs"
    write(out, "20260104-100000", verdict="fail", findings=[HIGH], config=SHOP, quick_check={"path": LONG_ROUTE})
    write(out, "20260104-090000", verdict="incomplete", config={**SHOP, "flow": "cart.flow.yaml"}, scope={"flow": LONG_FLOW})
    write(out, "20260103-100000", verdict="blocked", config=SHOP, quick_check={"path": "/a"})
    write(out, "20260102-100000", verdict="pass", config=SHOP, quick_check={"path": "/"})
    for minute in range(30):  # enough to scroll
        write(out, f"20260101-10{minute:02}00", verdict=("pass", "fail")[minute % 2], config=SHOP, quick_check={"path": f"/page-{minute}"})
    write(out, "20251231-100000", verdict="fail", findings=[HIGH], demo={"broken": "cors_missing"})
    add_flow(root, "localhostage.search.yaml", "search")
    old = os.getcwd()
    os.chdir(root)
    dash = DashboardServer(out, root, 0)
    threading.Thread(target=dash.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            yield {"browser": browser, "base": f"http://127.0.0.1:{dash.server_port}"}
            browser.close()
    finally:
        os.chdir(old)
        dash.shutdown()
        dash.server_close()


@pytest.fixture
def page(env: dict) -> Iterator[Page]:
    page = env["browser"].new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    yield page
    page.close()


def contrast(label: Locator) -> float:
    """Of the text against the label's own fill, which has to be there."""
    return label.evaluate("""e => { const s = getComputedStyle(e);
        const lum = c => { const [r, g, b, a = 1] = c.match(/[\\d.]+/g).map(Number); if (!a) return NaN;
            const [x, y, z] = [r, g, b].map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * x + 0.7152 * y + 0.0722 * z; };
        const [hi, lo] = [lum(s.color), lum(s.backgroundColor)].sort((a, b) => b - a); return (hi + 0.05) / (lo + 0.05); }""")


def assert_readable(row: Locator, width: int, state: str) -> None:
    label = row.locator(".verdict")
    box, whole, title = label.bounding_box(), row.bounding_box(), row.locator(".row-title").bounding_box()
    assert box and whole and title and label.is_visible(), state
    assert 0 <= box["x"] and box["x"] + box["width"] <= width, f"{state}: outside the {width}px screen"
    assert whole["y"] <= box["y"] and box["y"] + box["height"] <= whole["y"] + whole["height"], f"{state}: outside its row"
    assert title["x"] + title["width"] <= box["x"], f"{state}: the name runs under the verdict"
    assert abs(box["y"] - title["y"]) <= 6, f"{state}: the verdict belongs on the first line of the name"
    assert contrast(label) >= 4.5, f"{state}: hard to read"
    assert label.evaluate("e => [getComputedStyle(e).opacity, getComputedStyle(e).borderTopWidth]") == ["1", "1px"], state


@pytest.mark.parametrize("path", ["/", "/history"])
@pytest.mark.parametrize("width", WIDTHS)
def test_every_verdict_is_readable_at_rest_on_hover_and_with_focus(env: dict, page: Page, width: int, path: str) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(env["base"] + path)
    rows = page.locator(".row-opens")
    assert [r.locator(".verdict").inner_text().lower() for r in rows.all()[:4]] == ["fail", "incomplete", "blocked", "pass"]
    for row in rows.all()[:4]:
        assert_readable(row, width, "at rest")
        row.hover()
        assert_readable(row, width, "hover")
        page.mouse.move(0, 0)
        row.locator("a").focus()
        assert_readable(row, width, "focus")
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0


def edges(page: Page, selector: str, side: str) -> set[int]:
    return set(page.evaluate("([s, side]) => [...document.querySelectorAll(s)].map(e => Math.round(e.getBoundingClientRect()[side]))", [selector, side]))


@pytest.mark.parametrize("width", WIDTHS)
def test_history_columns_line_up_across_days(env: dict, page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{env['base']}/history")
    assert page.locator(".day").count() == 4
    assert len(edges(page, ".row-title", "left")) == 1 and len(edges(page, ".row-when", "right")) == 1
    if width == 390:
        assert edges(page, ".row .verdict", "right") == edges(page, ".row-when", "right"), "verdict and time share the right edge"
        assert not page.locator(".run-heads p").is_visible()
        for row in page.locator(".row").all()[:4]:
            title, verdict, result, when = (row.locator(s).bounding_box() for s in (".row-title", ".verdict", ".row-result", ".row-when"))
            assert title["y"] + title["height"] <= result["y"] + 1 and verdict["y"] + verdict["height"] <= when["y"] + 1
        return
    heads = page.locator(".run-heads span")
    assert heads.all_inner_texts() == ["Check", "Result", "When"]
    for i, (selector, side) in enumerate(((".row-title", "left"), (".row .verdict", "left"), (".row-when", "right"))):
        found = edges(page, selector, side)
        head = heads.nth(i).evaluate(f"e => Math.round(e.getBoundingClientRect().{side})")
        assert len(found) == 1 and abs(found.pop() - head) <= 1, f"{selector} is not under its heading"
    assert len(edges(page, ".row-result", "left")) == 1


@pytest.mark.parametrize("width", [1280, 390])
def test_verdicts_are_painted_at_every_scroll_position(env: dict, page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{env['base']}/history")
    seen = set()
    for _ in range(12):
        for i, label in enumerate(page.locator(".row .verdict").all()):
            box = label.bounding_box()
            if i not in seen and box and 0 <= box["y"] and box["y"] + box["height"] <= 800:
                painted = page.screenshot(clip=box)  # as it is on the screen right now, against the same spot without the label
                label.evaluate("e => { e.style.visibility = 'hidden'; }")
                assert page.screenshot(clip=box) != painted, f"label {i} is not painted"
                label.evaluate("e => { e.style.visibility = ''; }")
                seen.add(i)
        if page.evaluate("scrollY + innerHeight >= document.documentElement.scrollHeight - 1"):
            break
        page.mouse.wheel(0, 500)
        page.wait_for_timeout(60)
    assert len(seen) == page.locator(".row").count() == 34


@pytest.mark.parametrize("path", ["/", "/history", "/demos"])
def test_rows_and_navigation_answer_the_pointer_without_an_underline(env: dict, page: Page, path: str) -> None:
    page.goto(env["base"] + path)
    for link in page.locator(".row-title, .dash-nav a, .go, .brand").all():
        for act in (lambda: page.mouse.move(0, 0), link.hover, lambda: link.evaluate("e => e.focus()")):
            act()
            assert "underline" not in link.evaluate("e => getComputedStyle(e).textDecorationLine + getComputedStyle(e.firstElementChild || e).textDecorationLine")
    row = page.locator(".row-opens").first
    page.mouse.move(0, 0)
    page.evaluate("document.activeElement.blur()")
    page.wait_for_timeout(250)
    rest = row.evaluate("e => getComputedStyle(e).backgroundColor")
    row.hover()
    page.wait_for_timeout(250)
    assert row.evaluate("e => getComputedStyle(e).backgroundColor") != rest, "the surface answers"
    assert row.evaluate("e => getComputedStyle(e, '::after').borderTopStyle") == "solid", "and the chevron says it opens"


def test_keyboard_focus_outlines_the_whole_row_and_prose_links_stay_links(env: dict, page: Page) -> None:
    page.goto(f"{env['base']}/history")
    for _ in range(6):  # skip link, brand, three in the navigation, then the first run
        page.keyboard.press("Tab")
    ring = page.evaluate("""() => { const a = document.activeElement, s = getComputedStyle(a, '::after');
        return [a.className, s.outlineStyle, parseFloat(s.outlineWidth), parseFloat(s.width), a.closest('.row').clientWidth]; }""")
    assert ring[:2] == ["row-title", "solid"] and ring[2] >= 2 and abs(ring[3] - ring[4]) <= 1
    assert page.locator(".after-rows a").evaluate("e => getComputedStyle(e).textDecorationLine") == "underline"


@pytest.mark.parametrize("width", WIDTHS)
def test_nothing_covers_details_and_run(env: dict, page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    on_top = """e => { e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect();
        return [[0.5, 0.5], [0.1, 0.2], [0.9, 0.8]].every(([x, y]) => e.contains(document.elementFromPoint(r.x + r.width * x, r.y + r.height * y))); }"""
    page.goto(f"{env['base']}/")
    row = page.locator(".saved-list .row")
    assert row.locator("a").count() == 0, "a saved flow opens nothing, so its row is not a link"
    summary, run = row.locator("summary"), row.locator("button")
    assert summary.evaluate(on_top) and run.evaluate(on_top)
    summary.click()
    timeout = row.locator("input[name=timeout]")
    assert timeout.is_visible() and timeout.evaluate(on_top) and run.evaluate(on_top)
    timeout.fill("5")
    assert page.url == f"{env['base']}/", "opening Details stays on the page"
    page.goto(f"{env['base']}/demos")
    assert all(b.evaluate(on_top) for b in page.locator(".demo-list button").all())
    page.goto(f"{env['base']}/history")
    first = page.locator(".row-opens").first
    box = first.bounding_box()
    page.mouse.click(box["x"] + box["width"] - 4, box["y"] + box["height"] - 4)
    page.wait_for_url("**/runs/20260104-100000/overview")
