"""The page of a run in progress in Chromium: the panel stays where the form was, one status with the real stage, and what a stopped run says."""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest
from playwright.sync_api import Page

from localhostage.dashboard.progress import Progress
from tests.test_dashboard_browser import COMPARED, env  # noqa: F401  (env is a fixture)
from tests.test_new_check_browser import overflow, split

pytestmark = pytest.mark.browser


DETAILS = {"local": "http://localhost:5173", "live": "https://trail-mix.vercel.app", "path": "/search", "timeout": "30"}


def hold_job(env: dict, tmp_path: Path) -> tuple[threading.Event, str]:  # noqa: F811
    """A job that waits on an event, so the waiting page can be looked at without racing a real run."""
    gate, progress = threading.Event(), Progress()
    progress("live")
    job = env["server"].jobs.start("Quick Check /search", lambda: (gate.wait(20), tmp_path / "gone" / "report.json")[1],
                                   DETAILS, progress, "Quick Check")
    return gate, f"{env['dash']}/jobs/{job.id}"


@pytest.mark.parametrize("width, height", [(1440, 900), (1280, 800), (900, 1000), (390, 844)])
def test_the_panel_stays_where_the_form_was(env: dict, tmp_path: Path, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{env['dash']}/")
    before = page.locator(".check-form").bounding_box()
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        after = page.locator(".check-form").bounding_box()
        assert overflow(page) <= 0
        assert page.locator(".submitted dd").all_inner_texts() == list(DETAILS.values())
        status = page.locator(".phases").bounding_box()
        assert status["y"] + status["height"] <= height, "the stage it has got to is on the first screen"
    finally:
        gate.set()
    assert all(abs(before[k] - after[k]) <= 1 for k in ("x", "y", "width")), f"moved from {before} to {after}"


def test_one_status_says_the_real_stage_and_the_time(env: dict, tmp_path: Path) -> None:  # noqa: F811
    page: Page = env["page"]
    gate, url = hold_job(env, tmp_path)
    try:
        page.goto(url)
        assert (page.inner_text(".poster-about"), page.inner_text("h1").split("\n")[-1]) == ("Trail mix · Quick Check", "/search")
        assert page.locator("[role='status']").count() == 1 and re.fullmatch(r"Running on live\s\d+ s", page.inner_text("[role='status']"))
        assert page.inner_text("[aria-current='step']").startswith("Live")
        assert page.locator(".phase-done").count() == 2 and page.locator(".phase-waiting").count() == 1 and "%" not in page.inner_text("main")
        assert page.locator(".page-enters, .art-loose").count() == 0, "no entrance, and no loose letter before there is a result"
    finally:
        gate.set()


@pytest.mark.parametrize("width, height", [(1366, 650), (390, 844)])
def test_a_run_that_stopped_says_where_why_and_that_it_is_no_result(env: dict, width: int, height: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": height})
    progress = Progress()
    progress("local")
    details = {"local": env["local"], "live": env["live"], "path": "/", "timeout": "5"}
    jobs = env["server"].jobs
    job = jobs.start("Quick Check /", lambda: (_ for _ in ()).throw(RuntimeError("Could not start Chromium.")), details, progress, "Quick Check")
    while job.state == "running":
        page.wait_for_timeout(20)
    page.goto(f"{env['dash']}/jobs/{job.id}")
    assert re.fullmatch(r"The run stopped while running on local after \d+ s", page.inner_text("[role='alert']").replace("\n", " "))
    assert page.inner_text(".run-error") == "Could not start Chromium." and page.inner_text(".phase-stopped").startswith("Local")
    assert "This is not a result" in page.inner_text(".run-status") and page.locator(".verdict").count() == 0
    again = page.locator("button:has-text('Run it again')").bounding_box()
    assert again["y"] + again["height"] <= height and overflow(page) <= 0
    page.click("button:has-text('Run it again')")
    page.wait_for_url("**/overview", timeout=COMPARED)
    assert page.inner_text(".result h2") == "No differences found on /", "the same check ran"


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
