from pathlib import Path

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.capture import PREVIEW_BYTES, make_preview
from localhostage.flow import Flow, Step, Variant, load_flow
from localhostage.runner import Run, load_run, run_flow

EXAMPLE = Path(__file__).parent.parent / "flows" / "example.flow.yaml"


def test_preview_keeps_short_body_whole() -> None:
    assert make_preview(b'{"a": 1}') == ('{"a": 1}', False)


def test_preview_truncates_at_2kb() -> None:
    text, truncated = make_preview(b"x" * (PREVIEW_BYTES + 500))
    assert len(text) == PREVIEW_BYTES
    assert truncated


def test_preview_survives_a_cut_inside_a_multibyte_character() -> None:
    text, truncated = make_preview(b"a" * (PREVIEW_BYTES - 1) + "é".encode())
    assert truncated
    assert len(text) == PREVIEW_BYTES  # the half character becomes U+FFFD


def test_load_run_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Cannot read run file"):
        load_run(tmp_path)


def _run_good(out: Path) -> Run:
    flow = load_flow(EXAMPLE)
    with running_app("good") as app:
        return run_flow(app.frontend, flow, flow.variants[0], out)


@pytest.mark.browser
def test_good_run_records_api_request_with_body_preview(tmp_path: Path) -> None:
    run = _run_good(tmp_path)
    api = [r for r in run.requests if "/answer" in r.url]
    assert len(api) == 1
    r = api[0]
    assert (r.method, r.resource_type, r.status) == ("GET", "fetch", 200)
    assert r.failure == "" and r.duration_ms is not None
    assert r.headers["content-type"] == "application/json"
    assert "You asked: What is the capital of France?" in r.body_preview
    assert not r.body_truncated
    # the page itself is recorded too, without a body preview
    assert any(x.resource_type == "document" and x.body_preview == "" for x in run.requests)


@pytest.mark.browser
def test_run_json_loads_back_into_a_run(tmp_path: Path) -> None:
    run = _run_good(tmp_path)
    loaded = load_run(tmp_path / "run.json")
    assert loaded == run
    assert loaded.requests and loaded.steps
    assert (tmp_path / loaded.screenshots["final"]).is_file()
    assert "failure" not in loaded.screenshots


@pytest.mark.browser
def test_failing_step_saves_failure_screenshot(tmp_path: Path) -> None:
    flow = Flow(
        "bad",
        [Step("goto", {"value": "/"}), Step("click", {"value": "#nope"})],
        [Variant("default")],
    )
    with running_app("good") as app:
        run = run_flow(app.frontend, flow, flow.variants[0], tmp_path)
    assert (tmp_path / "failure.png").stat().st_size > 0
    assert set(run.screenshots) == {"failure", "final"}
    assert load_run(tmp_path).screenshots == run.screenshots


@pytest.mark.browser
def test_console_page_errors_and_404_are_recorded(tmp_path: Path) -> None:
    flow = Flow(
        "noisy",
        [Step("goto", {"value": "/"}), Step("wait_for", {"value": "#ready"})],
        [Variant("default")],
    )
    with running_app("noisy") as app:
        run = run_flow(app.frontend, flow, flow.variants[0], tmp_path)
    assert any(c.type == "error" and c.text == "bad thing" for c in run.console)
    assert any("404" in c.text for c in run.console)
    assert run.page_errors == ["boom"]
    missing = [r for r in run.requests if r.url.endswith("/missing")]
    assert missing[0].status == 404
