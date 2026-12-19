from pathlib import Path

import pytest

from fixtures.harness import running_app
from localhostage.flow import Flow, Step, Variant, load_flow
from localhostage.runner import run_flow

EXAMPLE = Path(__file__).parent.parent / "flows" / "example.flow.yaml"


@pytest.mark.browser
def test_example_flow_captures_answer_for_each_variant(tmp_path: Path) -> None:
    flow = load_flow(EXAMPLE)
    with running_app("good") as app:
        runs = {v.name: run_flow(app.frontend, flow, v, tmp_path / v.name) for v in flow.variants}
    assert all(r.ok for r in runs.values())
    assert runs["a"].captures["answer"] == "You asked: What is the capital of France?"
    assert runs["b"].captures["answer"] == "You asked: How do magnets work?"
    assert (tmp_path / "a").is_dir()


@pytest.mark.browser
def test_failing_step_is_reported_and_stops_the_run(tmp_path: Path) -> None:
    flow = Flow(
        "bad",
        [
            Step("goto", {"value": "/"}),
            Step("click", {"value": "#nope"}),
            Step("capture", {"name": "x", "selector": "#answer"}),
        ],
        [Variant("default")],
    )
    with running_app("good") as app:
        run = run_flow(app.frontend, flow, flow.variants[0], tmp_path / "out")
    assert not run.ok
    assert [s.ok for s in run.steps] == [True, False]
    assert "Timeout" in run.steps[1].error
    assert run.captures == {}
