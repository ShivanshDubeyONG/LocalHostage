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


def overflow(page: Page) -> int:
    """How far anything but the drawing sticks out. The page clips sideways so the lines can bleed, which hides scrollWidth."""
    return page.evaluate("""() => { const w = document.documentElement.clientWidth;
        const outside = [...document.querySelectorAll('body *')].filter(e => !e.closest('.artwork svg') && !e.closest('.skip'))
            .map(e => Math.round(e.getBoundingClientRect().right - w));
        return Math.max(document.documentElement.scrollWidth - w, ...outside); }""")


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


def test_form_comes_before_the_illustration_on_mobile_and_under_the_name_on_desktop(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{env['dash']}/")
    assert page.locator("#local").bounding_box()["y"] < page.locator(".artwork").bounding_box()["y"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(1300)  # both words have arrived
    form = page.locator(".check-form").bounding_box()
    first, second = (page.locator(".art-wide .art-type").nth(i).bounding_box() for i in (0, 1))
    assert second["y"] + second["height"] < form["y"]
    assert abs(first["x"] - form["x"]) <= 2 and abs(second["x"] + second["width"] - form["x"] - form["width"]) <= 4, "the name spans the form"


@pytest.mark.parametrize("width", [1440, 1280, 1000, 390])
def test_name_is_local_over_hostage_with_the_second_word_stepped_in(env: dict, width: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{env['dash']}/")
    words = page.locator(".artwork svg:visible .art-type")
    assert [w.locator("path").count() for w in words.all()] == [5, 7]
    page.wait_for_timeout(1300)  # both words have arrived
    local, hostage = (w.bounding_box() for w in words.all())
    gap = hostage["y"] - (local["y"] + local["height"])
    assert 0 <= gap < local["height"] * 0.2, "close enough to read as one name"
    assert local["x"] < hostage["x"] < local["x"] + local["width"], "HOSTAGE starts under LOCAL, stepped in"
    if width >= 1000:
        head, lede = page.locator("h1").bounding_box(), page.locator(".lede").bounding_box()
        assert max(b["x"] + b["width"] for b in (head, lede)) <= hostage["x"], "the heading keeps clear of the letters"
        assert min(head["y"], lede["y"]) >= local["y"] + local["height"]


def test_illustration_is_labelled_illustrative_and_shows_no_result(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    assert "Illustrative" in page.inner_text(".artwork figcaption")
    assert page.get_attribute(".artwork svg", "aria-label").startswith("Illustration")
    text = page.text_content(".artwork").lower()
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
        assert page.locator(".line-parts").count() == 0, "live must not look diverged before there is a result"
        assert "not known yet" in page.inner_text(".artwork figcaption")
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
    drawn = page.evaluate("""() => ({dash: getComputedStyle(document.querySelector('.line-live-core')).strokeDashoffset,
        beads: [...document.querySelectorAll('.art-wide .bead')].map(b => getComputedStyle(b).opacity)})""")
    assert drawn["dash"] == "0px" and set(drawn["beads"]) == {"1"}, "the whole drawing is there without motion"
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        assert page.evaluate("document.getAnimations().length") == 0
    finally:
        gate.set()


def test_entrance_plays_three_beats_once_and_live_settles_without_overshoot(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    # read while they play: a finished animation is no longer in the list
    beats = page.evaluate("""() => document.querySelector('.artwork').getAnimations({subtree: true}).filter(a => a.effect.target.closest('.art-wide'))
        .map(a => [a.animationName, a.effect.getComputedTiming()]).map(([n, t]) => [n, t.iterations, t.delay, t.endTime])""")
    ys = page.evaluate("""() => { const bead = [...document.querySelectorAll('.art-wide .bead-parts')].at(-1);
        const all = document.querySelector('.artwork').getAnimations({subtree: true}); all.forEach(a => a.pause());
        const at = t => { all.forEach(a => { a.currentTime = t; }); return new DOMMatrix(getComputedStyle(bead).transform).m42; };
        return [1500, 1700, 1900, 2100, 2300, 2500, 2800, 3500].map(at); }""")
    assert ys[0] > 150 and ys[-1] == 0, f"the last live step starts beside local and ends at its drawn place: {ys}"
    assert all(b <= a + 0.01 for a, b in zip(ys, ys[1:])), f"it moves one way only: {ys}"
    assert all(times == 1 and end <= 3200 for _, times, _, end in beats), "the entrance plays once and is over within 3.2 s"
    span = {name: (min(b[2] for b in beats if b[0] == name), max(b[3] for b in beats if b[0] == name)) for name in ("draw", "glide", "part-wide")}
    assert span["draw"][0] < span["glide"][0] < span["part-wide"][0] and span["draw"][1] < span["glide"][1] < span["part-wide"][1], span


def test_markers_glide_along_the_lines_to_their_drawn_places(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    beads = """t => { const all = document.querySelector('.artwork').getAnimations({subtree: true}); all.forEach(a => { a.pause(); a.currentTime = t; });
        return [...document.querySelectorAll('.art-wide .bead')].map(b => { const r = b.getBoundingClientRect(); return [r.x, r.y]; }); }"""
    early, late = page.evaluate(beads, 1100), page.evaluate(beads, 4000)
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{env['dash']}/")
    rest = page.evaluate(beads, 0)
    assert all(abs(a - b) < 1 for p, q in zip(late, rest) for a, b in zip(p, q)), "the way ends where the marker belongs"
    assert all(e[0] < r[0] - 5 for e, r in zip(early, rest)), "they come in from the left"
    local, live = early[::2], early[1::2]
    assert all(abs(a[0] - b[0]) < 12 for a, b in zip(local, live)), "local and live markers travel together"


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
