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

from showcase.build import DOWNLOAD, RECORDED, SOURCE, Site
from tests.test_showcase import PAGES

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
            if href in (SOURCE, DOWNLOAD.url):
                continue
            links.nth(i).click()
            page.wait_for_url(re.compile(re.escape(href.rsplit("../", 1)[-1]) + "$"))
            anchor = href.partition("#")[2]
            assert page.locator(f'[id="{anchor}"]').is_visible() if anchor else page.locator("h1, img").count(), f"{name}: {href}"
            clicked += 1
    assert clicked > 60 and wrong == []


# the second is as wide as a heading gets where no condensed font is installed
@pytest.mark.parametrize("font", ["", "Verdana, 'DejaVu Sans'"], ids=["own font", "wide font"])
@pytest.mark.parametrize("width, height", [(1920, 1080), (1366, 650), (1280, 600), (1024, 768), (768, 1024), (390, 844), (320, 640)])
def test_the_first_screen_has_the_sentence_and_both_actions_and_nothing_lies_over_them(browser: Browser, base: str, width: int, height: int, font: str) -> None:
    page, _ = open_page(browser, (width, height))
    page.goto(base)
    if font:
        page.add_style_tag(content=f":root {{ --display: {font} }}")
    head = page.locator("h1").bounding_box()
    for name in ("Try the demo", "Download for Windows"):
        action = page.get_by_role("link", name=name).bounding_box()
        assert head and action and head["y"] + head["height"] <= action["y"] and action["y"] + action["height"] <= height
        assert 0 <= action["x"] and action["x"] + action["width"] <= width
    if width > 992:  # here the sentence stands on the stage, under LOCAL and beside HOSTAGE
        local, hostage = (w.bounding_box() for w in page.locator(".artwork svg.art-local:visible .art-word").all())
        assert local["y"] + local["height"] <= head["y"], "the sentence is under LOCAL"
        text = page.evaluate("() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('h1')); return r.getBoundingClientRect().right }")
        assert text <= hostage["x"], "the sentence keeps clear of HOSTAGE"
    cells = page.locator(".show-says")
    assert [cells.nth(i).evaluate("e => e.scrollWidth <= e.clientWidth") for i in range(2)] == [True] * 2


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_no_page_scrolls_sideways_and_every_screenshot_loads(browser: Browser, base: str, size: tuple[int, int]) -> None:
    page, wrong = open_page(browser, size)
    for name in PAGES:
        page.goto(base + name)
        unfold(page)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, name
        for shot in page.locator(".shot img").all():
            shot.scroll_into_view_if_needed()
            assert shot.evaluate("i => i.decode().then(() => i.naturalWidth)") == 1280, name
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
