"""Run phases: what the pipeline reports, and how the waiting page lists them."""
from __future__ import annotations

from pathlib import Path

import pytest

from localhostage import check_cmd, pair
from localhostage.config import Config
from localhostage.dashboard.progress import PHASES, Progress, phase_rows
from localhostage.flow import Flow, Step, Variant
from localhostage.runner import Run


def flow(*variants: str) -> Flow:
    return Flow("f", [Step("goto", {"value": "/"})], [Variant(v, {}) for v in variants])


def states(progress: Progress, failed: bool = False) -> list[str]:
    return [r["state"] for r in phase_rows(progress, failed)]


def test_phase_rows() -> None:
    progress = Progress()
    assert states(progress) == ["waiting"] * 4  # started, but nothing reported yet
    progress("local", "variant b, 2 of 2")
    assert states(progress) == ["done", "now", "waiting", "waiting"]
    assert [r["detail"] for r in phase_rows(progress)] == ["", "variant b, 2 of 2", "", ""]
    assert states(progress, failed=True) == ["done", "stopped", "waiting", "waiting"]


def test_progress_knows_when_the_phase_changed_and_from_what() -> None:
    progress = Progress()
    progress("local")
    progress("live", "first attempt")
    progress.since -= 5
    progress("live", "second attempt")  # still the same phase
    assert (progress.before, progress.phase, progress.detail) == ("local", "live", "second attempt") and progress.age >= 5
    progress("report")
    assert progress.before == "live" and progress.age < 1


@pytest.mark.parametrize("retry, order", [(False, ["scan", "local", "live", "report"]), (True, ["local", "live", "scan", "report"])])
def test_pipeline_reports_each_phase_as_it_starts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, retry: bool, order: list[str]) -> None:
    seen: list[str] = []
    monkeypatch.setattr(pair, "run_flow", lambda url, flow, variant, *a, **k: Run(url=url, variant=variant.name))
    monkeypatch.setattr(check_cmd, "_scan", lambda url, timeout: (None, "not scanned in this test"))
    cfg = Config(local_url="http://localhost:1", live_url="http://localhost:2", flow="f.yaml")
    check_cmd.run_pipeline(cfg, str(tmp_path), flow=flow("default"), retry_live_once=retry, on_phase=lambda p, d: seen.append(p))
    assert seen == order
    assert set(seen) == {key for key, _ in PHASES}


def test_variants_are_named_only_when_there_is_more_than_one(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(pair, "run_flow", lambda url, flow, variant, *a, **k: Run(url=url, variant=variant.name))
    cfg = Config(local_url="http://localhost:1", live_url="http://localhost:2", flow="f.yaml")
    seen: list[tuple[str, str]] = []
    pair.run_pair(cfg, flow("a", "b"), tmp_path, on_phase=lambda p, d: seen.append((p, d)))
    assert seen == [("local", "variant a, 1 of 2"), ("live", "variant a, 1 of 2"), ("local", "variant b, 2 of 2"), ("live", "variant b, 2 of 2")]
