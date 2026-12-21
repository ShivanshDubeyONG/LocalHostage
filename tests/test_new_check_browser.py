"""New Check and its waiting page in Chromium: submit against fixtures, focus, the handoff, motion, no sideways scroll."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import Page

from localhostage.dashboard.progress import Progress
from tests.test_dashboard_browser import env, run_form  # noqa: F401  (env is a fixture)

pytestmark = pytest.mark.browser

QA_DIR = Path(__file__).resolve().parent.parent / "runs" / "qa-new-check"  # runs/ is gitignored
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
    form, name = page.locator(".check-form").bounding_box(), page.locator(".art-wide .art-type").bounding_box()
    assert name["y"] + name["height"] < form["y"]
    assert abs(name["width"] - form["width"]) <= 4, "the name and the form strip share one width"


@pytest.mark.parametrize("width, rows", [(1280, 1), (390, 2)])
def test_name_reads_localhostage_on_one_line_or_stacked(env: dict, width: int, rows: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{env['dash']}/")
    words = page.locator(".artwork svg:visible .art-type")
    assert [w.locator("path").count() for w in words.all()] == ([12] if rows == 1 else [5, 7])  # LOCALHOSTAGE, or LOCAL over HOSTAGE
    lefts = [round(w.bounding_box()["x"]) for w in words.all()]
    assert len(set(lefts)) == 1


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
    QA_DIR.mkdir(parents=True, exist_ok=True)
    for name, width, height in (("desktop", 1280, 800), ("mobile", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{env['dash']}/")
        page.screenshot(path=str(QA_DIR / f"new-check-{name}.png"), full_page=True)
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


def test_live_eases_away_once_without_overshoot_and_stays_there(env: dict) -> None:  # noqa: F811
    page: Page = env["page"]
    page.goto(f"{env['dash']}/")
    ys = page.evaluate("""() => { const bead = [...document.querySelectorAll('.art-wide .bead-parts')].at(-1);
        const all = document.querySelector('.artwork').getAnimations({subtree: true}); all.forEach(a => a.pause());
        const at = t => { all.forEach(a => { a.currentTime = t; }); return new DOMMatrix(getComputedStyle(bead).transform).m42; };
        return [900, 1100, 1300, 1500, 1700, 2000, 2300, 2700, 3500].map(at); }""")
    assert ys[0] < -30 and ys[-1] == 0, f"the last live step starts beside local and ends at its drawn place: {ys}"
    assert all(b >= a - 0.01 for a, b in zip(ys, ys[1:])), f"it moves one way only: {ys}"
    ends = page.evaluate("document.querySelector('.artwork').getAnimations({subtree: true}).map(a => a.effect.getComputedTiming()).map(t => [t.iterations, t.endTime])")
    assert all(n == 1 and end <= 3000 for n, end in ends), "the entrance plays once and is over within 3 s"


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
