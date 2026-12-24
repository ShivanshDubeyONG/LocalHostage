"""The built showcase in Chromium, behind a plain file server and straight from disk. No LocalHostage server is running."""
from __future__ import annotations

import functools
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Browser, Page, sync_playwright

from showcase.build import RECORDED, Installer, Site
from tests.test_showcase import LISTING, OUTSIDE, PAGES, SETUP

pytestmark = pytest.mark.browser

DESKTOP, PHONE = (1366, 650), (390, 844)


class QuietFiles(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("showcase") / "dist"
    Site(RECORDED, out).build()
    return out


@pytest.fixture(scope="module")
def base(built: Path) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietFiles, directory=str(built)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


def open_page(browser: Browser, size: tuple[int, int]) -> tuple[Page, list[str]]:
    """A page and the list of everything that went wrong in it: console messages, page errors, failed or outside requests."""
    page = browser.new_context(viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce").new_page()
    wrong: list[str] = []
    page.on("console", lambda m: wrong.append(m.text))
    page.on("pageerror", lambda e: wrong.append(str(e)))
    # a screenshot that was still loading when the next page opened is cancelled, which is not a fault
    page.on("requestfailed", lambda r: wrong.append(f"{r.failure} {r.url}") if r.failure != "net::ERR_ABORTED" else None)
    page.on("response", lambda r: wrong.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    return page, wrong


def unfold(page: Page) -> None:
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_every_link_of_every_page_can_be_clicked_and_shows_its_target(browser: Browser, base: str, size: tuple[int, int]) -> None:
    page, wrong = open_page(browser, size)
    clicked = 0
    for name in PAGES:
        page.goto(base + name)
        links = page.locator("a:not(.skip)")
        for i in range(links.count()):
            page.goto(base + name)
            unfold(page)
            href = links.nth(i).get_attribute("href") or ""
            if href in OUTSIDE:
                continue
            links.nth(i).click()
            page.wait_for_url(re.compile(re.escape(href.rsplit("../", 1)[-1]) + "$"))
            anchor = href.partition("#")[2]
            assert page.locator(f'[id="{anchor}"]').is_visible() if anchor else page.locator("h1, img").count(), f"{name}: {href}"
            clicked += 1
    assert clicked > 60 and wrong == []


# the second is as wide as text gets where neither Segoe UI nor a condensed font is installed, as on Linux
@pytest.mark.parametrize("font", ["", "Verdana, 'DejaVu Sans'"], ids=["own font", "wide font"])
@pytest.mark.parametrize("width, height", [(1920, 1080), (1440, 900), (1366, 650), (1280, 600), (1024, 768), (768, 1024), (390, 844), (360, 640), (320, 640)])
def test_the_first_screen_has_the_sentence_and_both_actions_and_nothing_lies_over_them(browser: Browser, base: str, width: int, height: int, font: str) -> None:
    page, _ = open_page(browser, (width, height))
    page.goto(base)
    if font:
        page.add_style_tag(content=f":root {{ --display: {font}; --sans: {font} }}")
    head, name = page.locator("h1").bounding_box(), page.locator(".show-local svg:visible").bounding_box()
    assert head and name and name["y"] + name["height"] < head["y"], "the sentence has its own space under the name"
    boxes = [page.locator(action).bounding_box() for action in (".show-main", ".show-actions a:not(.show-main)")]
    for box in boxes:
        assert box and box["y"] + box["height"] <= height and 0 <= box["x"] and box["x"] + box["width"] <= width
        assert box["x"] >= head["x"] + head["width"] if width > 992 else box["y"] >= head["y"] + head["height"]
    assert boxes[0] and boxes[1] and boxes[0]["height"] > boxes[1]["height"] - 1


@pytest.mark.parametrize("name, store, installer", [("Download for Windows", "", None), ("Download Windows installer", "", SETUP), ("Get it from Microsoft Store", LISTING, None)])
@pytest.mark.parametrize("width, height", [(1366, 650), (768, 1024), (390, 844), (320, 640)])
def test_every_kind_of_download_has_its_button_and_the_demo_on_the_first_screen(browser: Browser, tmp_path: Path, width: int, height: int, name: str, store: str, installer: Installer | None) -> None:
    Site(RECORDED, tmp_path / "dist", store, installer).build()
    page, _ = open_page(browser, (width, height))
    page.goto((tmp_path / "dist/index.html").as_uri())
    for action in (name, "Try the demo"):
        box = page.get_by_role("link", name=action).first.bounding_box()
        assert box and box["y"] + box["height"] <= height and 0 <= box["x"] and box["x"] + box["width"] <= width


@pytest.mark.parametrize("width, columns", [(1440, 2), (1366, 2), (390, 1)])
def test_the_guide_has_the_example_beside_each_step_or_under_it(browser: Browser, base: str, width: int, columns: int) -> None:
    page, _ = open_page(browser, (width, 800))
    page.goto(base + "save-a-flow.html")
    assert page.get_by_role("link", name="Back to setup").bounding_box()["y"] < 200
    for step in page.locator(".show-walk > li").all():
        text, example = step.locator("> div").bounding_box(), step.locator("figure").bounding_box()
        if columns == 2:
            assert example["x"] >= text["x"] + text["width"] and abs(example["y"] - text["y"]) < 2
        else:
            assert example["y"] >= text["y"] + text["height"] and example["x"] + example["width"] <= width


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_no_page_scrolls_sideways_and_every_screenshot_loads(browser: Browser, base: str, size: tuple[int, int]) -> None:
    page, wrong = open_page(browser, size)
    for name in PAGES:
        page.goto(base + name)
        unfold(page)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, name
        for shot in page.locator(":is(.shot, .show-shot) img").all():
            shot.scroll_into_view_if_needed()
            assert shot.evaluate("i => i.decode().then(() => i.naturalWidth)") == 1280, name
        for shot in page.locator(".show-screen img").all():
            shot.scroll_into_view_if_needed()
            assert shot.evaluate("i => i.decode().then(() => [`${i.naturalWidth}`, `${i.naturalHeight}`].join() === [i.getAttribute('width'), i.getAttribute('height')].join())"), "the page keeps the right space for it"
    assert wrong == []


def test_it_works_opened_from_disk(browser: Browser, built: Path) -> None:
    page, wrong = open_page(browser, DESKTOP)
    page.goto((built / "index.html").as_uri())
    page.get_by_role("link", name="Try the demo").click()
    page.get_by_role("link", name="View live console").click()
    assert page.locator("#console-default-live").is_visible()
    shot = page.locator(".shot img").first
    shot.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.shot img').naturalWidth > 0")
    page.get_by_role("link", name="Overview").click()
    page.get_by_role("link", name="See the passing retest").click()
    assert page.locator(".verdict").inner_text() == "Pass"
    assert wrong == []
