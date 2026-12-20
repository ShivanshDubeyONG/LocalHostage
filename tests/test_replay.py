"""replay.json: the flow and timeout a check ran with, reused by retest."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from localhostage import cli, pair
from localhostage.demo_apps.harness import running_app
from localhostage.flow import FlowError, load_flow, parse_flow
from localhostage.replay import REPLAY_FILE, load_replay, save_replay
from localhostage.runner import load_run
from localhostage.runs import list_run_dirs

FLOW_YAML = """\
# a comment that must not be copied
name: replay test
owner: someone  # a key LocalHostage ignores
steps:
  - goto: /
  - fill: {selector: "#q", value: "${q}"}
  - click: "#ask"
  - wait_for: "#answer"
  - capture: {name: answer, selector: "#answer"}
variants:
  - {name: first, values: {q: "replay question one"}}
  - {name: second, values: {q: "replay question two"}}
"""
# what someone might change the file to after the run; retest must not pick this up
EDITED_YAML = """\
name: edited
steps:
  - goto: /missing
  - wait_for: "#never"
variants:
  - {name: edited, values: {}}
"""


# unit tests

def test_saved_flow_loads_back_identical_without_comments_or_unknown_keys(tmp_path: Path) -> None:
    source = tmp_path / "f.flow.yaml"
    source.write_text(FLOW_YAML, encoding="utf-8")
    flow = load_flow(source)
    save_replay(flow, 42.5, tmp_path)
    text = (tmp_path / REPLAY_FILE).read_text(encoding="utf-8")
    assert "comment" not in text and "owner" not in text and "someone" not in text
    assert load_replay(tmp_path) == (flow, 42.5)
    loaded, _ = load_replay(tmp_path)
    assert [s.kind for s in loaded.steps] == ["goto", "fill", "click", "wait_for", "capture"]
    assert [(v.name, v.values) for v in loaded.variants] == [
        ("first", {"q": "replay question one"}), ("second", {"q": "replay question two"})]
    # placeholders are kept as written; the values are substituted when the flow runs
    assert loaded.steps[1].args == {"selector": "#q", "value": "${q}"}


def test_flow_without_variants_round_trips(tmp_path: Path) -> None:
    flow = parse_flow({"steps": [{"goto": "/"}]})
    save_replay(flow, 10.0, tmp_path)
    assert load_replay(tmp_path) == (flow, 10.0)


def test_no_replay_file_is_none(tmp_path: Path) -> None:
    assert load_replay(tmp_path) is None


@pytest.mark.parametrize("content, words", [
    ("{not json", "Cannot read"),
    ('{"format": 99, "flow": {}}', "not a replay file"),
    ('{"format": 1, "timeout_s": 5, "flow": {"steps": []}}', "damaged"),
    ('{"format": 1, "timeout_s": 0, "flow": {"steps": [{"goto": "/"}]}}', "bad timeout_s"),
    ('{"format": 1, "timeout_s": true, "flow": {"steps": [{"goto": "/"}]}}', "bad timeout_s"),
])
def test_damaged_replay_file_is_a_plain_error(tmp_path: Path, content: str, words: str) -> None:
    (tmp_path / REPLAY_FILE).write_text(content, encoding="utf-8")
    with pytest.raises(FlowError, match=words):
        load_replay(tmp_path)


# browser and CLI

@pytest.fixture
def timeouts(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """timeout_ms of every run_flow call, while still running the real flow."""
    seen: list[int] = []
    real = pair.run_flow

    def recording(url, flow, variant, out_dir, timeout_ms):
        seen.append(timeout_ms)
        return real(url, flow, variant, out_dir, timeout_ms)

    monkeypatch.setattr(pair, "run_flow", recording)
    return seen


def first_check(tmp_path: Path, local: str, live: str, *extra: str) -> tuple[Path, Path, Path]:
    flow = tmp_path / "src" / "replay.flow.yaml"
    flow.parent.mkdir()
    flow.write_text(FLOW_YAML, encoding="utf-8")
    config = tmp_path / "src" / "localhostage.yaml"
    config.write_text(f"local_url: {local}\nlive_url: {live}\nflow: {flow}\n", encoding="utf-8")
    out = tmp_path / "runs"
    assert cli.main(["check", "--config", str(config), "--out", str(out), *extra]) == 0
    return flow, out, list_run_dirs(out)[-1]


def fill_values(run_dir: Path) -> dict[str, str]:
    """variant folder -> the value its fill step typed, read from the live run.json."""
    found = {}
    for variant in sorted(p.name for p in run_dir.iterdir() if p.is_dir()):
        steps = load_run(run_dir / variant / "live").steps
        found[variant] = next(s.args["value"] for s in steps if s.kind == "fill")
    return found


ORIGINAL_VALUES = {"first": "replay question one", "second": "replay question two"}


@pytest.mark.browser
def test_retest_reuses_saved_flow_and_timeout_after_the_flow_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeouts: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    with running_app("good") as local, running_app("good") as live:
        flow, out, first = first_check(tmp_path, local.frontend, live.frontend, "--timeout", "7")
        assert timeouts == [7000] * 4  # two variants, local and live
        saved = json.loads((first / REPLAY_FILE).read_text(encoding="utf-8"))
        assert saved["timeout_s"] == 7.0
        assert [v["name"] for v in saved["flow"]["variants"]] == ["first", "second"]
        assert fill_values(first) == ORIGINAL_VALUES

        # edit the flow file, then retest from another folder
        flow.write_text(EDITED_YAML, encoding="utf-8")
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)
        timeouts.clear()
        assert cli.main(["retest", str(first)]) == 0
        assert timeouts == [7000] * 4
        second = list_run_dirs(out)[-1]
        assert second != first and fill_values(second) == ORIGINAL_VALUES
        # the new run saves the same flow and timeout, so retesting it repeats them again
        assert load_replay(second) == load_replay(first)

        # delete the flow file: the saved copy is still enough
        os.remove(flow)
        timeouts.clear()
        assert cli.main(["retest", str(second)]) == 0
        assert timeouts == [7000] * 4
        assert fill_values(list_run_dirs(out)[-1]) == ORIGINAL_VALUES
    err = capsys.readouterr().err
    assert "warning" not in err and "Traceback" not in err


@pytest.mark.browser
def test_retest_of_an_old_run_without_replay_file_warns_and_uses_the_flow_file(
    tmp_path: Path, timeouts: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    with running_app("good") as local, running_app("good") as live:
        flow, out, first = first_check(tmp_path, local.frontend, live.frontend, "--timeout", "7")
        os.remove(first / REPLAY_FILE)  # what a run from an older version looks like
        flow.write_text(FLOW_YAML.replace("name: second", "name: renamed"), encoding="utf-8")
        capsys.readouterr()
        timeouts.clear()
        assert cli.main(["retest", str(first)]) == 0
    err = capsys.readouterr().err
    assert err.startswith("warning:")
    assert "before LocalHostage saved the flow and timeout" in err
    assert str(flow.resolve()) in err and "default timeout of 10s" in err
    # the old behaviour: the flow file as it is now, and the default timeout
    assert timeouts == [10000] * 4
    assert sorted(fill_values(list_run_dirs(out)[-1])) == ["first", "renamed"]


@pytest.mark.browser
def test_demo_runs_save_no_replay_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "runs"
    assert cli.main(["demo", "--broken", "none", "--out", str(out)]) == 0
    run = list_run_dirs(out)[-1]
    assert (run / "report.json").exists() and not (run / REPLAY_FILE).exists()
