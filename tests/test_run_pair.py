from pathlib import Path

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.config import Config
from localhostage.flow import Flow, Step, Variant, load_flow
from localhostage.pair import run_dir, run_pair
from localhostage.runner import load_run

EXAMPLE = Path(__file__).parent.parent / "flows" / "example.flow.yaml"


def _config(url: str) -> Config:
    return Config(local_url=url, live_url=url, flow=str(EXAMPLE))


@pytest.mark.browser
def test_good_on_both_sides_gives_matching_pairs(tmp_path: Path) -> None:
    flow = load_flow(EXAMPLE)
    with running_app("good") as app:
        pairs = run_pair(_config(app.frontend), flow, tmp_path)
    assert [p.variant for p in pairs] == ["a", "b"]
    for p in pairs:
        assert p.local.ok and p.live.ok
        assert len(p.local.steps) == len(p.live.steps) == 5
        assert p.local.captures == p.live.captures
        assert p.local.captures["answer"].startswith("You asked: ")
    assert pairs[0].local.captures != pairs[1].local.captures


@pytest.mark.browser
def test_runs_are_saved_in_separate_folders(tmp_path: Path) -> None:
    flow = load_flow(EXAMPLE)
    with running_app("good") as app:
        pairs = run_pair(_config(app.frontend), flow, tmp_path)
    dirs = {run_dir(tmp_path, v.name, s) for v in flow.variants for s in ("local", "live")}
    assert len(dirs) == 4
    for d in dirs:
        assert (d / "run.json").is_file() and (d / "final.png").is_file()
    assert load_run(run_dir(tmp_path, "b", "live")).captures == pairs[1].live.captures


@pytest.mark.browser
def test_missing_selector_is_recorded_not_raised(tmp_path: Path) -> None:
    flow = Flow(
        "bad",
        [Step("goto", {"value": "/"}), Step("click", {"value": "#nope"})],
        [Variant("default")],
    )
    with running_app("good") as app:
        (pair,) = run_pair(_config(app.frontend), flow, tmp_path)
    for run in (pair.local, pair.live):
        assert not run.ok
        assert [s.ok for s in run.steps] == [True, False]
        assert "Timeout" in run.steps[1].error
        assert "failure" in run.screenshots
