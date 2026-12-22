"""The page of a run in progress in Chromium: same layout as the form, the real phase, and a stage that shows the running side."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from playwright.sync_api import Page

from localhostage.dashboard.progress import Progress
from tests.test_dashboard_browser import env  # noqa: F401  (env is a fixture)
from tests.test_new_check_browser import overflow, split

pytestmark = pytest.mark.browser


def hold_job(env: dict, tmp_path: Path) -> tuple[threading.Event, str]:  # noqa: F811
    """A job that waits on an event, so the waiting page can be looked at without racing a real run."""
    gate, progress = threading.Event(), Progress()
    progress("live")
    details = {"local": "http://localhost:5173", "live": "https://app.example", "path": "/search", "timeout": "30"}
    job = env["server"].jobs.start("Quick Check /search", lambda: (gate.wait(20), tmp_path / "gone" / "report.json")[1],
                                   details, progress)
    return gate, f"{env['dash']}/jobs/{job.id}"


@pytest.mark.parametrize("width, height", [(1440, 900), (1280, 800), (900, 1000), (390, 844)])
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
        assert page.locator(".page-enters, .art-loose").count() == 0, "no entrance, and no loose letter before there is a result"
    finally:
        gate.set()


def shown(page: Page) -> float:
    """split() without the margins: the live side goes past both ends of the stage to the edges of the window."""
    return min(100, max(0, split(page)))


def test_stage_of_the_waiting_page_turns_to_the_side_that_is_running(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    gate, url = hold_job(env, tmp_path)
    progress = next(iter(env["server"].jobs.jobs.values())).progress
    try:
        for phase, before, after in (("local", 0, 100), ("live", 100, 0), ("report", 0, 67.8)):
            progress(phase)
            page.goto(url)
            assert page.locator(".poster-moves").count() == 1, phase
            at = lambda ms: page.evaluate(f"document.querySelector('.poster').getAnimations({{subtree: true}}).forEach(a => {{ a.pause(); a.currentTime = {ms}; }})")  # noqa: E731
            at(0)
            assert shown(page) == before, phase
            at(900)
            assert shown(page) == after, phase
            progress.since -= 3  # the page has loaded itself again since the phase began
            page.goto(url)
            assert page.locator(".poster-moves").count() == 0 and shown(page) == after, "it moves once per phase, not on every reload"
    finally:
        gate.set()


def test_reduced_motion_stops_every_animation_at_its_final_state(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{env['dash']}/")
    assert page.evaluate("document.getAnimations().length") == 0
    assert page.evaluate("[...document.querySelectorAll('.art-local path')].every(e => getComputedStyle(e).transform === 'none')")
    assert split(page) == 72.3 and page.locator(".artwork").is_visible(), "the finished stage is there at once"
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        assert page.evaluate("document.getAnimations().length") == 0
    finally:
        gate.set()
