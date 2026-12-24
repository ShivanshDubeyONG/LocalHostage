"""New Check in Chromium: submit against fixtures, focus, the stage above the form, no sideways scroll."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from playwright.sync_api import Page

from tests.qa import qa_dir
from tests.test_dashboard_browser import COMPARED, env, run_form  # noqa: F401  (env is a fixture)

pytestmark = pytest.mark.browser

FORM_FIELDS = ("local", "live", "path", "timeout")


def overflow(page: Page) -> int:
    """How far anything but the name sticks out. The page clips sideways while the words slide in, which hides scrollWidth."""
    return page.evaluate("""() => { const w = document.documentElement.clientWidth;
        const outside = [...document.querySelectorAll('body *')].filter(e => !e.closest('.artwork') && !e.closest('.skip'))
            .map(e => Math.round(e.getBoundingClientRect().right - w));
        return Math.max(document.documentElement.scrollWidth - w, ...outside); }""")


def words(page: Page) -> list[dict]:
    """Where LOCAL and HOSTAGE are once the entrance is over."""
    page.evaluate("""new Promise(done => { let quiet = 0; const look = () => {
        quiet = document.getAnimations().length ? 0 : quiet + 1;
        quiet > 3 ? done() : requestAnimationFrame(look); }; look(); })""")
    return [w.bounding_box() for w in page.locator(".artwork svg.art-local:visible .art-word").all()]


def split(page: Page) -> float:
    """Where the live side begins, in percent of the stage: 0 is all live, 100 or more is all local."""
    return round(page.evaluate("""() => { const live = document.querySelector('.art-window').getBoundingClientRect().x, art = document.querySelector('.artwork').getBoundingClientRect();
        return (live - art.x) / art.width * 100; }"""), 1)


def test_fixture_submission_starts_a_run_and_reaches_its_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    run_form(page, env["dash"], env["local"], env["live"])  # /search is 200 locally and 500 on the fixture live side
    assert page.url.endswith("/overview")
    assert (page.inner_text("h1"), page.inner_text(".result h2")) == ("/search", "Live returned HTTP 500")
    assert env["errors"] == []


@pytest.mark.parametrize("width, height", [(1440, 900), (1280, 800), (1024, 768), (900, 1000), (768, 1024), (390, 844)])
def test_form_has_no_sideways_scroll_and_stays_in_view(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    assert overflow(page) <= 0, f"scrolls sideways at {width}px"
    for selector in ("#local", "#live", "#path", "#timeout", "button:has-text('Run comparison')"):
        box = page.locator(selector).bounding_box()
        assert box and 0 <= box["x"] and box["x"] + box["width"] <= width, f"{selector} leaves the {width}px viewport"
        assert box["y"] + box["height"] <= height, f"{selector} is below the fold at {width}x{height}"


@pytest.mark.parametrize("width", [1440, 1280, 1249, 1240, 1024, 900, 768, 390])
def test_both_urls_have_room_and_the_form_folds_before_its_cells_get_cramped(env: dict, width: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{env['dash']}/")
    for field in ("#local", "#live"):
        page.fill(field, "https://your-app.onrender.com")
        assert page.locator(field).evaluate("e => e.scrollWidth <= e.clientWidth"), f"{field} cuts off a hosted URL at {width}px"
    tops = {f: page.locator(f"#{f}").bounding_box()["y"] for f in FORM_FIELDS} | {"run": page.locator(".run-button").bounding_box()["y"]}
    rows = [sorted(k for k in tops if tops[k] == y) for y in sorted(set(tops.values()))]
    if width >= 1249:
        assert rows == [["live", "local", "path", "run", "timeout"]]
    elif width >= 768:
        assert rows == [["live", "local"], ["path", "run", "timeout"]]
    else:
        assert rows == [["local"], ["live"], ["path", "timeout"], ["run"]]


def test_form_comes_before_the_artwork_on_mobile_and_under_the_name_on_desktop(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{env['dash']}/")
    assert page.locator("#local").bounding_box()["y"] < page.locator(".artwork").bounding_box()["y"]
    page.set_viewport_size({"width": 1280, "height": 800})
    form = page.locator(".check-form").bounding_box()
    first, second = words(page)
    assert second["y"] + second["height"] < form["y"]
    assert abs(first["x"] - form["x"]) <= 2 and abs(second["x"] + second["width"] - form["x"] - form["width"]) <= 4, "the name spans the form"


@pytest.mark.parametrize("width", [1440, 1280, 1000, 390])
def test_name_is_local_over_hostage_with_the_second_word_stepped_in(env: dict, width: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{env['dash']}/")
    local, hostage = words(page)
    assert [w.locator("path").count() for w in page.locator(".artwork svg.art-local:visible .art-word > g").all()] == [5, 7]
    gap = hostage["y"] - (local["y"] + local["height"])
    assert 0 <= gap < local["height"] * 0.2, "close enough to read as one name"
    assert local["x"] < hostage["x"] < local["x"] + local["width"], "HOSTAGE starts under LOCAL, stepped in"
    if width >= 1000:
        head = page.locator("h1").bounding_box()
        assert head["x"] + head["width"] <= hostage["x"], "the heading keeps clear of the letters"
        assert head["y"] >= local["y"] + local["height"]


def test_artwork_is_one_name_solid_on_local_and_hollow_on_live(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    words(page)
    assert page.get_attribute(".artwork", "aria-hidden") == "true" and "llustrat" not in page.content()
    assert page.locator(".artwork :is(figcaption, title, [role], [aria-label], a, [tabindex])").count() == 0
    letters = """side => [...document.querySelectorAll(`.art-wide.art-${side} g g path`)].map(e => [e.getAttribute('class') || '',
        getComputedStyle(e).fill.replace(/["-].*/, ''), getComputedStyle(e).stroke !== 'none', getComputedStyle(e).transform === 'none'])"""
    assert page.evaluate(letters, "local") == [["", "url(", False, True]] * 12, "twelve solid letters"
    live = page.evaluate(letters, "live")
    assert [x for x in live if not x[0]] == [["", "url(", True, True]] * 11, "eleven outlines in their place"
    assert [x[0] for x in live if x[0]] == ["art-gap", "art-shade", "art-loose"] and live[-3][0] == "art-loose", "and the A of HOSTAGE beside its own"
    copy, heading = page.locator(".art-heading"), page.locator("h1")
    assert copy.inner_text() == heading.inner_text() and copy.bounding_box() == heading.bounding_box(), "the light heading lies exactly on the dark one"
    assert split(page) == 67.8, "the edge runs down the stem of the T"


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
    run_form(page, env["dash"], env["local"], env["live"])  # a real fixture run so "Projects" is not empty
    for name, width, height in (("desktop", 1280, 800), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{env['dash']}/")
        page.screenshot(path=str(qa_dir("new-check") / f"new-check-{name}.png"), full_page=True)
        assert overflow(page) <= 0


def test_stage_does_not_react_to_the_pointer_or_to_the_form(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    words(page)
    stage, rest = page.locator(".artwork").bounding_box(), split(page)
    for share in (0.2, 0.9):
        page.mouse.move(stage["x"] + stage["width"] * share, stage["y"] + 40)
        page.wait_for_timeout(250)
        assert split(page) == rest
    for field in ("#local", "#live"):
        page.focus(field)
        page.wait_for_timeout(250)
        assert split(page) == rest, field
    assert page.evaluate("document.querySelector('.poster').getAnimations({subtree: true}).filter(a => a.playState === 'running' && a.transitionProperty === 'transform').length") == 0


@pytest.mark.parametrize("width", [1280, 390])
def test_recent_runs_and_history_share_their_columns(env: dict, tmp_path: Path, width: int) -> None:  # noqa: F811
    from tests.test_dashboard_history import write
    from tests.test_saved_flows import add_flow
    for day, path in (("20260101", "/search"), ("20260102", "/a/much/longer/route/than/the/other/one?with=a&query=string")):
        write(tmp_path / "runs", f"{day}-100000", verdict="pass", quick_check={"path": path}, config={"live_url": "https://app.example"})
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 900})
    columns = """() => ['.row-title', '.outcome', '.row-when'].map(s => [...new Set([...document.querySelectorAll('.runs ' + s)]
        .map(e => Math.round(e.getBoundingClientRect()[s === '.row-title' || innerWidth > 400 ? 'left' : 'right'])))])"""
    page.goto(f"{env['dash']}/")
    assert "localhostage save-flow" in page.inner_text(".ledger-line")
    alone = page.evaluate(columns)
    add_flow(tmp_path, "localhostage.search.yaml", "search")
    page.reload()
    assert page.locator(".saved-list .row").count() == 1 and page.locator(".ledger-line").count() == 0
    assert page.evaluate(columns) == alone and all(len(edge) == 1 for edge in alone)
    page.goto(f"{env['dash']}/history")
    assert page.evaluate(columns) == alone, "a name, a verdict and a time stand at the same place on both pages"


def test_after_deploying_opens_under_the_form_without_moving_it(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    before = page.locator(".check-form").bounding_box()
    assert not page.locator(".after-steps").is_visible()
    page.focus(".after-deploy summary")
    page.keyboard.press("Enter")
    assert page.locator(".after-steps li").count() == 3 and page.locator(".after-steps").is_visible()
    text = page.inner_text(".after-body")
    for part in ("localhostage check --local http://localhost:5173 --live https://your-app.onrender.com --path /search",
                 "localhostage check --ci --config localhostage.yaml", "on demand after a deploy today", "started by hand", "successful-deploy trigger"):
        assert part in text
    assert page.locator(".check-form").bounding_box() == before


def test_run_with_enter_goes_through_the_waiting_page_to_the_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    seen: list[str] = []
    page.on("framenavigated", lambda f: seen.append(f.url))
    page.goto(f"{env['dash']}/")
    page.fill("#local", env["local"])
    page.fill("#live", env["live"])
    page.fill("#path", "/search")
    page.focus("#path")
    started = time.monotonic()
    page.keyboard.press("Enter")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert any("/jobs/" in u for u in seen), f"never showed the waiting page: {seen}, {time.monotonic() - started:.1f}s"
    assert env["errors"] == []
