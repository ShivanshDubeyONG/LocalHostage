"""save-flow: answers -> a flow file the normal parser loads, a config, and no overwrites."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from localhostage import cli
from localhostage.config import ConfigError, load_config
from localhostage.flow import load_flow
from localhostage.save_flow import FlowAnswers, check_answers, flow_data, flow_text, run_save_flow

FLAGS = [
    "save-flow", "--name", "search", "--local", "http://localhost:5173", "--live", "https://app.example.com",
    "--path", "/search", "--input", "#q", "--value", "rice", "--submit", "click", "--button", "#go",
    "--result", "#results", "--expect", "Results for rice",
]


def answers(**kw: str) -> FlowAnswers:
    base = dict(name="search", local_url="http://localhost:5173", live_url="https://a.example", path="/search",
                input_selector="#q", input_value="rice", submit="click", button="#go", result="#results", expect="rice")
    base.update(kw)
    return check_answers(FlowAnswers(**base))


def test_flow_data_has_the_steps_in_order() -> None:
    assert flow_data(answers())["steps"] == [
        {"goto": "/search"},
        {"fill": {"selector": "#q", "value": "rice"}},
        {"click": "#go"},
        {"expect_text": {"selector": "#results", "text": "rice"}},
    ]


def test_enter_and_no_expected_text() -> None:
    steps = flow_data(answers(submit="enter", button="", expect=""))["steps"]
    assert steps[2] == {"press": {"selector": "#q", "key": "Enter"}}
    assert steps[3] == {"wait_for": "#results"}


def test_page_only_flow() -> None:
    steps = flow_data(answers(input_selector="", input_value="", submit="none", button=""))["steps"]
    assert steps == [{"goto": "/search"}, {"expect_text": {"selector": "#results", "text": "rice"}}]


@pytest.mark.parametrize("kw, message", [
    ({"name": "My Search"}, "--name"),
    ({"input_value": ""}, "go together"),
    ({"button": ""}, "needs --button"),
    ({"submit": "enter", "input_selector": "", "input_value": ""}, "needs --input"),
    ({"result": ""}, "--result is required"),
    ({"submit": "hover"}, "--submit must be"),
    ({"path": "search"}, "single /"),
])
def test_bad_answers_are_refused(kw: dict[str, str], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        answers(**kw)


def test_flow_text_is_commented_yaml_with_quoted_selectors() -> None:
    text = flow_text(answers(), date(2026, 12, 21))
    assert text.startswith("# Saved by `localhostage save-flow` on 2026-12-21.\n# Steps: open /search, type 'rice' into #q, click #go, expect #results to contain 'rice'.\n")
    assert yaml.safe_load(text)["steps"][2] == {"click": "#go"}  # '#' must not turn into a comment


def test_cli_writes_flow_and_config_that_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(FLAGS) == 0
    out = capsys.readouterr().out
    assert "localhostage check --config localhostage.yaml" in out
    flow = load_flow(tmp_path / "flows" / "search.flow.yaml")
    assert [s.kind for s in flow.steps] == ["goto", "fill", "click", "expect_text"]
    cfg = load_config(tmp_path / "localhostage.yaml")
    assert (cfg.local_url, cfg.live_url, cfg.flow) == ("http://localhost:5173", "https://app.example.com", "flows/search.flow.yaml")


def test_existing_config_gets_a_named_one_and_nothing_is_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    (tmp_path / "localhostage.yaml").write_text("keep me\n", encoding="utf-8")
    assert cli.main(FLAGS) == 0
    assert (tmp_path / "localhostage.yaml").read_text(encoding="utf-8") == "keep me\n"
    assert (tmp_path / "localhostage.search.yaml").exists()
    capsys.readouterr()
    assert cli.main(FLAGS) == 2  # the same name again: refused, nothing changed
    assert "already exists" in capsys.readouterr().err


def test_missing_flags_without_a_terminal_are_listed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_save_flow({"name": "x"}, None, str(tmp_path), interactive=False) == 2
    err = capsys.readouterr().err
    assert "--local" in err and "--live" in err and "--path" in err and "--result" in err
    assert list(tmp_path.iterdir()) == []


def test_terminal_answers_are_asked_for(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    replies = iter(["search", "http://localhost:5173", "https://a.example", "/search", "#q", "rice", "enter", "#results", "rice"])
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return next(replies)

    assert run_save_flow({}, None, str(tmp_path), interactive=True, ask=ask) == 0
    assert not any("Button" in p for p in asked)  # enter needs no button
    steps = yaml.safe_load((tmp_path / "flows" / "search.flow.yaml").read_text(encoding="utf-8"))["steps"]
    assert steps[2] == {"press": {"selector": "#q", "key": "Enter"}}


def test_from_run_fills_targets_and_route(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_dir = tmp_path / "runs" / "20261221-100000"
    run_dir.mkdir(parents=True)
    report = {"created": "x", "verdict": "fail", "findings": [], "runs": [], "quick_check": {"path": "/search"},
              "config": {"local_url": "http://localhost:5173", "live_url": "https://a.example", "flow": "quick check: /search"}}
    (run_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    values = {"name": "search", "result": "#results", "expect": "rice"}
    assert run_save_flow(values, str(run_dir), str(tmp_path), interactive=False) == 0
    cfg = load_config(tmp_path / "localhostage.yaml")
    assert cfg.live_url == "https://a.example"
    assert load_flow(tmp_path / "flows" / "search.flow.yaml").steps[0].args == {"value": "/search"}


def test_all_required_flags_means_no_questions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # on Windows stdin from NUL says isatty() is True, so a complete command must not ask anything
    def ask(prompt: str) -> str:
        raise AssertionError(f"asked {prompt!r}")

    values = {"name": "home", "local_url": "http://localhost:5173", "live_url": "https://a.example", "path": "/", "result": "h1"}
    assert run_save_flow(values, None, str(tmp_path), interactive=True, ask=ask) == 0
    assert yaml.safe_load((tmp_path / "flows" / "home.flow.yaml").read_text(encoding="utf-8"))["steps"] == [{"goto": "/"}, {"wait_for": "h1"}]


def test_input_ending_mid_questions_is_a_plain_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def ask(prompt: str) -> str:
        raise EOFError

    assert run_save_flow({}, None, str(tmp_path), interactive=True, ask=ask) == 2
    assert "Give the missing values as flags" in capsys.readouterr().err
