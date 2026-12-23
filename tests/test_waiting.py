"""What the waiting page and the Retest tab say, from recorded state only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from localhostage.dashboard.jobs import FAILED, Job
from localhostage.dashboard.progress import Progress
from localhostage.dashboard.run_retest import retest_view
from localhostage.dashboard.waiting import clock, job_view, retest_details
from localhostage.replay import save_replay
from localhostage.quick_check import quick_flow

TARGETS = {"local": "http://localhost:5173", "live": "https://trail-mix.vercel.app"}


def progress(*phases: tuple[str, str]) -> Progress:
    p = Progress()
    for phase, detail in phases:
        p(phase, detail)
    return p


def test_the_clock_is_short() -> None:
    assert [clock(s) for s in (0.4, 59.9, 61, 600)] == ["0 s", "59 s", "1 min 01 s", "10 min 00 s"]


def test_the_project_and_the_route_stay_visible_and_the_stage_is_the_recorded_one() -> None:
    seen = job_view(Job("1", "Quick Check /search?q=1", details={**TARGETS, "path": "/search?q=1", "timeout": "30"}, progress=progress(("scan", ""), ("live", "variant b, 2 of 2")), ran="Quick Check"))
    assert (seen["about"], seen["what"], seen["now"]) == ("Trail mix · Quick Check", "/search", "Running on live, variant b, 2 of 2")
    assert [value for _, _, value in seen["fields"]] == [TARGETS["local"], TARGETS["live"], "/search?q=1", "30"]
    assert [p["state"] for p in seen["phases"]] == ["done", "done", "now", "waiting"] and seen["again"] == {}


@pytest.mark.parametrize("at, says", [
    (progress(("local", "")), "The run stopped while running on local"),
    (progress(("report", "")), "The run stopped while comparing and writing the report"),
    (progress(), "The run stopped before its first stage"),
    (None, "The run stopped"),
])
def test_a_stopped_run_names_the_stage_it_had_reached(at: Progress | None, says: str) -> None:
    details = {**TARGETS, "path": "/", "timeout": "30"}
    seen = job_view(Job("1", "x", FAILED, details=details, progress=at, ran="Quick Check"))
    assert seen["stopped"] == says and seen["again"] == details and not seen["refresh"]
    assert job_view(Job("1", "x", FAILED, details=details, progress=at, ran="Retest"))["again"] == {}, "only a Quick Check can be sent again from its fields"


def test_a_retest_says_what_it_repeats(tmp_path: Path) -> None:
    config = {"local_url": TARGETS["local"], "live_url": TARGETS["live"], "flow": "x.yaml"}
    (tmp_path / "report.json").write_text(json.dumps({"config": config, "findings": [], "quick_check": {"path": "/docs"}}), encoding="utf-8")
    assert retest_details(tmp_path) == {**TARGETS, "path": "/docs"}, "an older run did not save its timeout"
    save_replay(quick_flow("/docs"), 12.0, tmp_path)
    assert retest_details(tmp_path) == {**TARGETS, "path": "/docs", "timeout": "12"}


@pytest.mark.parametrize("sizes, title", [
    ({"fixed": 1}, "1 earlier finding is fixed"),
    ({"fixed": 3}, "All 3 earlier findings are fixed"),
    ({"fixed": 1, "still present": 2}, "2 earlier findings are still present"),
    ({"new": 1, "not verified": 1}, "1 new finding, 1 not verified"),
    ({"still present": 1, "not verified": 2}, "1 earlier finding is still present, 2 not verified"),
    ({"not verified": 1, "fixed": 1}, "1 earlier finding is not verified"),
    ({}, "No findings in either run"),
])
def test_the_retest_title_never_hides_what_was_not_verified(tmp_path: Path, sizes: dict[str, int], title: str) -> None:
    item: dict[str, Any] = {"check_id": "x", "severity": "high", "title": "t", "reason": "live step 1 ended at https://shop.example/, not at https://shop.example/search as before"}
    diff = {group: [item] * sizes.get(group, 0) for group in ("fixed", "not verified", "still present", "new")}
    (tmp_path / "retest.json").write_text(json.dumps({"compared_to": "20260102-100000", "diff": diff}), encoding="utf-8")
    seen = retest_view(tmp_path)
    assert seen and (seen["title"], seen["before"]) == (title, "2 Jan 2026, 10:00")
    assert [name for name, _ in seen["groups"]] == ["still present", "new", "not verified", "fixed"]
    assert all("https://" not in f["reason"] for _, items in seen["groups"] for f in items)
