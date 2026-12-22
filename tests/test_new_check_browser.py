"""New Check and its waiting page in Chromium: submit against fixtures, focus, the handoff, motion, no sideways scroll."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import Page

from localhostage.dashboard.progress import Progress
from tests.qa import qa_dir
from tests.test_dashboard_browser import env, run_form  # noqa: F401  (env is a fixture)

pytestmark = pytest.mark.browser

FORM_FIELDS = ("local", "live", "path", "timeout")
OLIVE = "rgb(98, 125, 87)"  # --olive in base.css


def overflow(page: Page) -> int:
    """How far anything but the name sticks out. The page clips sideways while the words slide in, which hides scrollWidth."""
    return page.evaluate("""() => { const w = document.documentElement.clientWidth;
        const outside = [...document.querySelectorAll('body *')].filter(e => !e.closest('.artwork svg') && !e.closest('.skip'))
            .map(e => Math.round(e.getBoundingClientRect().right - w));
        return Math.max(document.documentElement.scrollWidth - w, ...outside); }""")


def words(page: Page) -> list[dict]:
    """Where LOCAL and HOSTAGE are once the entrance is over."""
    page.evaluate("document.querySelector('.artwork').getAnimations({subtree: true}).forEach(a => a.finish())")
    return [w.bounding_box() for w in page.locator(".artwork svg:visible .art-type").all()]


def test_fixture_submission_starts_a_run_and_reaches_its_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    run_form(page, env["dash"], env["local"], env["live"])  # /search is 200 locally and 500 on the fixture live side
    assert page.url.endswith("/overview")
    assert page.inner_text("h1") == "Live behaves differently from local."
    assert env["errors"] == []


@pytest.mark.parametrize("width, height", [(1440, 900), (1280, 800), (390, 844)])
def test_form_has_no_sideways_scroll_and_stays_in_view(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    assert overflow(page) <= 0, f"scrolls sideways at {width}px"
    for selector in ("#local", "#live", "#path", "#timeout", "button:has-text('Run comparison')"):
        box = page.locator(selector).bounding_box()
        assert box and 0 <= box["x"] and box["x"] + box["width"] <= width, f"{selector} leaves the {width}px viewport"
        assert box["y"] + box["height"] <= height, f"{selector} is below the fold at {width}x{height}"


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
    assert [w.locator("path").count() for w in page.locator(".artwork svg:visible .art-type").all()] == [5, 7]
    local, hostage = words(page)
    gap = hostage["y"] - (local["y"] + local["height"])
    assert 0 <= gap < local["height"] * 0.2, "close enough to read as one name"
    assert local["x"] < hostage["x"] < local["x"] + local["width"], "HOSTAGE starts under LOCAL, stepped in"
    if width >= 1000:
        head = page.locator("h1").bounding_box()
        assert head["x"] + head["width"] <= hostage["x"], "the heading keeps clear of the letters"
        assert head["y"] >= local["y"] + local["height"]


def test_artwork_is_the_name_and_nothing_else(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    assert page.get_attribute(".artwork", "aria-hidden") == "true"
    assert page.text_content(".artwork").strip() == "" and "llustrat" not in page.content()
    assert page.locator(".artwork :is(figcaption, title, [role], [aria-label], a, [tabindex])").count() == 0
    drawn = page.evaluate("""() => [...document.querySelectorAll('.art-wide :is(path, rect, circle, line, polygon, image, use)')]
        .filter(e => !e.closest('clipPath')).map(e => [!!e.closest('.art-type'), getComputedStyle(e).fill, getComputedStyle(e).stroke])""")
    assert drawn == [[True, OLIVE, "none"]] * 12, "twelve letters in one colour, nothing behind or across them"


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
    for name, width, height in (("desktop", 1280, 800), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{env['dash']}/")
        page.screenshot(path=str(qa_dir("new-check") / f"new-check-{name}.png"), full_page=True)
        assert overflow(page) <= 0


def hold_job(env: dict, tmp_path: Path) -> tuple[threading.Event, str]:  # noqa: F811
    """A job that waits on an event, so the waiting page can be looked at without racing a real run."""
    gate, progress = threading.Event(), Progress()
    progress("live")
    details = {"local": "http://localhost:5173", "live": "https://app.example", "path": "/search", "timeout": "30"}
    job = env["server"].jobs.start("Quick Check /search", lambda: (gate.wait(20), tmp_path / "gone" / "report.json")[1],
                                   details, progress)
    return gate, f"{env['dash']}/jobs/{job.id}"


@pytest.mark.parametrize("width, height", [(1440, 900), (1280, 800), (390, 844)])
def test_waiting_page_keeps_the_form_layout(env: dict, tmp_path: Path, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    before = [page.locator(s).first.bounding_box() for s in ("#local", "#live", "#path", "#timeout", ".run-face")]
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        after = [page.locator(".submitted dd").nth(i).bounding_box() for i in range(4)] + [page.locator(".run-face").bounding_box()]
        assert overflow(page) <= 0
    finally:
        gate.set()
    for a, b in zip(before, after):
        assert all(abs(a[k] - b[k]) <= 1 for k in ("x", "y", "width", "height")), f"moved from {a} to {b}"


def test_waiting_page_shows_the_real_phase_and_no_percentage(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        assert page.inner_text(".run-face").startswith("Run on live")
        assert page.inner_text("[aria-current='step'] strong") == "Run on live"
        assert page.locator(".phase-done").count() == 2 and page.locator(".phase-waiting").count() == 1
        assert page.get_attribute(".run-track", "aria-valuenow") is None and "%" not in page.inner_text("main")
        assert page.evaluate("document.querySelector('.artwork').getAnimations({subtree: true}).length") == 0, \
            "this page reloads itself, so the name must not enter again"
    finally:
        gate.set()


def test_button_squashes_without_moving_its_hit_target(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    button, face = page.locator(".run-button"), page.locator(".run-face")
    rest, rest_face = button.bounding_box(), face.bounding_box()
    page.mouse.move(rest["x"] + 40, rest["y"] + 20)
    page.mouse.down()
    page.wait_for_timeout(200)
    assert button.bounding_box() == rest
    assert face.bounding_box()["height"] < rest_face["height"] - 3
    page.mouse.move(0, 0)  # released off the button, so nothing is submitted
    page.mouse.up()
    assert page.url == f"{env['dash']}/"


def test_reduced_motion_stops_every_animation_at_its_final_state(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{env['dash']}/")
    assert page.evaluate("document.getAnimations().length") == 0
    moved = page.evaluate("[...document.querySelectorAll('.art-word, .art-type')].map(e => getComputedStyle(e).transform)")
    assert set(moved) == {"none"}, "the finished name is there at once"
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        assert page.evaluate("document.getAnimations().length") == 0
    finally:
        gate.set()


# pause the entrance and look at one moment of it: how far each word is from its place, and the colours in use
AT = """t => { document.querySelector('.artwork').getAnimations({subtree: true}).forEach(a => { a.pause(); a.currentTime = t; });
    const at = s => new DOMMatrix(getComputedStyle(document.querySelector('.art-wide ' + s)).transform);
    return {side: [at('.art-word-1').m41, at('.art-word-2').m41], down: [at('.art-word-1 .art-type').m42, at('.art-word-2 .art-type').m42],
        fills: [...new Set([...document.querySelectorAll('.art-wide .art-type path')].map(e => getComputedStyle(e).fill))]}; }"""


def test_entrance_brings_in_local_then_hostage_and_plays_once(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    # read while they play: a finished animation is no longer in the list
    beats = page.evaluate("""() => document.querySelector('.artwork').getAnimations({subtree: true})
        .map(a => [a.effect.target.closest('.art-word').classList[1], a.animationName, a.effect.getComputedTiming()])
        .filter(([, , t]) => t).map(([word, name, t]) => [word, name, t.iterations, t.delay, t.endTime])""")
    assert {(word, name) for word, name, *_ in beats} == {(w, n) for w in ("art-word-1", "art-word-2") for n in ("slide-in", "rise")}
    assert all(times == 1 and end <= 2500 for _, _, times, _, end in beats)
    first, second = ({b[3] for b in beats if b[0] == word} for word in ("art-word-1", "art-word-2"))
    assert len(first) == len(second) == 1 and 200 <= max(second) - max(first) <= 500, "two beats, the second close behind"
    shots = [page.evaluate(AT, t) for t in (0, 200, 400, 600, 800, 1000, 1400, 1800, 2500)]
    for word, sign in ((0, -1), (1, 1)):
        side, down = [s["side"][word] * sign for s in shots], [s["down"][word] for s in shots]
        assert side == sorted(side, reverse=True) and down == sorted(down, reverse=True), "each word only ever comes closer"
        assert side[0] > 0 and down[0] > 300 and side[-1] == down[-1] == 0, "and stops in its place without going past it"
    assert all(s["down"][0] < s["down"][1] for s in shots[1:5]), "LOCAL leads"
    assert all(s["fills"] == [OLIVE] for s in shots), "the letters keep one colour"


def test_form_and_text_stay_put_and_usable_during_the_entrance(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    places = """t => { document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; });
        return [...document.querySelectorAll('h1, .check-form input, .run-button, .form-foot summary, .form-foot a, .dash-nav a')]
            .map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, getComputedStyle(e).opacity].join(); }); }"""
    page.goto(f"{env['dash']}/")
    seen = [page.evaluate(places, t) for t in (0, 300, 600, 1200, 2500)]
    assert all(s == seen[0] for s in seen)
    page.evaluate("document.getAnimations().forEach(a => { a.currentTime = 500; })")
    page.click("#local", timeout=2000)  # Playwright checks that the input is still and that nothing covers it
    page.keyboard.type("http://localhost:1")
    assert page.input_value("#local") == "http://localhost:1"
    at_rest = words(page)
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{env['dash']}/")
    assert words(page) == at_rest, "without motion the name is where the entrance ends"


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
    page.wait_for_url("**/overview", timeout=60_000)
    assert any("/jobs/" in u for u in seen), f"never showed the waiting page: {seen}, {time.monotonic() - started:.1f}s"
    assert env["errors"] == []
