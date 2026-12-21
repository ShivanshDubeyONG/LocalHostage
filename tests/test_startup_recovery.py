"""The startup retry in the verdict, exit code, CLI, report, dashboard, replay and shareable JSON.

The browser tests run the real CLI in Chromium against a local flaky site (tests/flaky_site.py).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Callable

import pytest

from localhostage import cli, startup_retry
from localhostage.export_cmd import build_export
from localhostage.replay import REPLAY_FILE, load_replay, load_retry_live_once, save_replay
from localhostage.report_html import render_report
from localhostage.retest import retest_once
from localhostage.startup_recovery import startup_view
from tests.flaky_site import FlakySite
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_startup_retry import FLOW, only_run, sites  # noqa: F401  (sites is a fixture)


@pytest.fixture(autouse=True)
def short_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startup_retry, "RETRY_DELAY_S", 0.05)


def check(tmp_path: Path, live: FlakySite, local: FlakySite, *extra: str) -> int:
    return cli.main(["check", "--local", local.url, "--live", live.url, "--out", str(tmp_path / "runs"),
                     "--timeout", "1", "--retry-live-once", *extra])


def report_of(tmp_path: Path) -> dict:
    return json.loads((only_run(tmp_path) / "report.json").read_text(encoding="utf-8"))


# ---- recovered after a 503: still a failure ----

@pytest.mark.browser
def test_recovered_503_keeps_the_failing_exit_code_and_shows_both_attempts(
    tmp_path: Path, sites: Callable[..., FlakySite], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert check(tmp_path, sites(["503"]), sites()) == 1  # the same code as a 503 without the retry
    out = capsys.readouterr().out
    assert "live_first_load_failed" in out and "Recovered on retry" in out
    assert "Attempt 1: HTTP 503" in out and "Attempt 2: HTTP 200" in out
    assert "cold start" not in out.lower() and "Failed again" not in out
    report = report_of(tmp_path)
    assert report["verdict"] == "fail" and report["status"] == "complete"
    assert report["startup_retry"]["variants"][0]["result"] == "recovered"
    # the first attempt's 503 request is still in the live evidence
    live = json.loads((only_run(tmp_path) / "default" / "live" / "run.json").read_text(encoding="utf-8"))
    assert [r["status"] for r in live["requests"]][:2] == [503, 200]
    assert not any(f["check_id"] in ("http_error_status", "request_failed", "resource_failed_live") for f in report["findings"])


@pytest.mark.browser
def test_recovered_503_html_report_and_dashboard_and_ci_json(
    tmp_path: Path, sites: Callable[..., FlakySite], dash: Dash, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    live = sites(["503"])
    assert check(tmp_path, live, sites(), "--ci") == 1
    shared = json.loads(capsys.readouterr().out)
    assert shared["verdict"] == "fail" and shared["exit_code"] == 1
    variant = shared["startup_retry"]["variants"][0]
    assert variant["result"] == "recovered"
    assert [(a["number"], a["outcome"], a["status"]) for a in variant["attempts"]] == [(1, "http_error", 503), (2, "ok", 200)]
    assert all(isinstance(a["elapsed_ms"], float) for a in variant["attempts"])
    text = json.dumps(shared)
    assert live.url not in text and "127.0.0.1" not in text and "://" not in text
    assert shared["findings"][0]["check_id"] == "live_first_load_failed"
    assert shared["findings"][0]["http_statuses"] == [{"side": "live", "status": 503}]

    run = only_run(tmp_path)
    html = (run / "report.html").read_text(encoding="utf-8")
    assert "Recovered on retry" in html and "Attempt 1: HTTP 503" in html and "cold start" not in html.lower()
    page = dash.get(f"/runs/{run.name}/overview").text
    assert "Recovered on retry" in page and "Attempt 2: HTTP 200" in page and "cold start" not in page.lower()
    download = dash.get(f"/runs/{run.name}/summary.json").json()
    assert download["startup_retry"] == shared["startup_retry"]


# ---- recovered after a timeout: incomplete, and no failed-request finding for the aborted try ----

@pytest.mark.browser
def test_recovered_timeout_is_incomplete_with_exit_2_and_no_false_finding(
    tmp_path: Path, sites: Callable[..., FlakySite], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert check(tmp_path, sites(["hang"]), sites()) == 2
    out = capsys.readouterr().out
    assert "Recovered on retry" in out and "timed out after" in out
    report = report_of(tmp_path)
    assert report["verdict"] == "incomplete" and report["findings"] == []
    assert "only the retry loaded" in report["problems"][0]
    # the aborted first request stays in run.json
    live = json.loads((only_run(tmp_path) / "default" / "live" / "run.json").read_text(encoding="utf-8"))
    assert live["requests"][0]["failure"] and live["requests"][1]["status"] == 200


# ---- failed again ----

@pytest.mark.browser
def test_failed_again_is_labelled_and_fails(tmp_path: Path, sites: Callable[..., FlakySite],
                                            capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert check(tmp_path, sites([], after="503"), sites()) == 1
    out = capsys.readouterr().out
    assert "Failed again" in out and "Recovered on retry" not in out and "cold start" not in out.lower()
    assert "Attempt 1: HTTP 503" in out and "Attempt 2: HTTP 503" in out
    assert "the verdict and exit code are the same" not in out  # that note is only for a recovery
    assert report_of(tmp_path)["startup_retry"]["variants"][0]["result"] == "failed_again"


# ---- replay ----

@pytest.mark.browser
def test_retest_replays_with_the_retry_setting(tmp_path: Path, sites: Callable[..., FlakySite],
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    local, live = sites(), sites(["503"])
    check(tmp_path, live, local)
    first = only_run(tmp_path)
    assert json.loads((first / REPLAY_FILE).read_text(encoding="utf-8"))["retry_live_once"] is True
    assert load_retry_live_once(first)
    live.script, live.root_hits = ["503"], 0  # fail the first load again
    _, report, report_path, _ = retest_once(str(first), out_dir=str(tmp_path / "again"))
    assert report["startup_retry"]["variants"][0]["result"] == "recovered"
    assert load_retry_live_once(report_path.parent)


# ---- older runs and runs without the flag ----

def test_replay_without_the_flag_is_unchanged_and_reads_as_off(tmp_path: Path) -> None:
    save_replay(FLOW, 10.0, tmp_path)
    assert "retry_live_once" not in json.loads((tmp_path / REPLAY_FILE).read_text(encoding="utf-8"))
    assert load_retry_live_once(tmp_path) is False
    assert load_replay(tmp_path) == (FLOW, 10.0)


def test_load_retry_live_once_is_false_for_old_or_damaged_files(tmp_path: Path) -> None:
    assert load_retry_live_once(tmp_path) is False  # no replay.json: a run from before replay existed
    (tmp_path / REPLAY_FILE).write_text("{not json", encoding="utf-8")
    assert load_retry_live_once(tmp_path) is False
    (tmp_path / REPLAY_FILE).write_text(json.dumps({"retry_live_once": "yes"}), encoding="utf-8")
    assert load_retry_live_once(tmp_path) is False


OLD_REPORT = {
    "created": "2026-01-01T10:00:00", "verdict": "pass", "status": "complete", "problems": [], "findings": [],
    "config": {"local_url": "http://127.0.0.1:1", "live_url": "http://127.0.0.1:2", "flow": "quick check: /"},
    "runs": [{"variant": "default", "local": {"ok": True, "steps": 1, "requests": 1, "console_messages": 0, "page_errors": 0, "failed_step": "", "captures": {}},
              "live": {"ok": True, "steps": 1, "requests": 1, "console_messages": 0, "page_errors": 0, "failed_step": "", "captures": {}}}],
}


def test_older_report_renders_and_exports_without_a_retry_section(tmp_path: Path) -> None:
    assert startup_view(OLD_REPORT) is None
    assert "startup_retry" not in build_export(OLD_REPORT)
    html = render_report(OLD_REPORT, tmp_path)
    assert "Live startup retry" not in html


def test_old_run_json_without_attempts_loads_and_renders_in_the_dashboard(tmp_path: Path, dash: Dash) -> None:
    from tests.test_dashboard_views import write_run

    run = write_run(tmp_path / "runs", "20260101-100000", verdict="pass")
    for run_json in run.glob("*/*/run.json"):
        data = json.loads(run_json.read_text(encoding="utf-8"))
        data.pop("attempts", None)  # as written before the retry existed
        run_json.write_text(json.dumps(data), encoding="utf-8")
    page = dash.get("/runs/20260101-100000/overview")
    assert page.status_code == 200 and "Live startup retry" not in page.text


@pytest.mark.browser
def test_a_run_without_the_flag_shows_no_retry_section(tmp_path: Path, sites: Callable[..., FlakySite],
                                                       capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    cli.main(["check", "--local", sites().url, "--live", sites().url, "--out", str(tmp_path / "runs"), "--timeout", "1", "--ci"])
    shared = json.loads(capsys.readouterr().out)
    assert "startup_retry" not in shared
    assert "startup_retry" not in report_of(tmp_path)
    assert "Live startup retry" not in (only_run(tmp_path) / "report.html").read_text(encoding="utf-8")


# ---- the shareable JSON is an allowlist ----

def test_shared_attempt_data_keeps_only_validated_numbers_and_fixed_values() -> None:
    hostile = {**OLD_REPORT, "startup_retry": {"enabled": True, "variants": [
        {"variant": "PLANTED-VARIANT", "result": "PLANTED-RESULT", "url": "https://planted.example/x",
         "attempts": [
             {"number": 1, "outcome": "PLANTED-OUTCOME", "status": 99999, "elapsed_ms": math.nan,
              "url": "https://planted.example/a", "error": "Timeout PLANTED"},
             {"number": 2, "outcome": "ok", "status": True, "elapsed_ms": "12"},
             {"number": 3, "outcome": "ok", "status": 200, "elapsed_ms": 5},
         ]},
        {"result": "recovered", "attempts": [
            {"number": 1, "outcome": "http_error", "status": 503, "elapsed_ms": 12.345},
            {"number": 2, "outcome": "ok", "status": 200, "elapsed_ms": -4}]},
    ]}}
    shared = build_export(hostile)["startup_retry"]
    text = json.dumps(shared)
    assert "PLANTED" not in text and "planted" not in text and "NaN" not in text
    assert shared["variants"][0] == {"result": None, "attempts": [
        {"number": 1, "outcome": None, "status": None, "elapsed_ms": None},
        {"number": 2, "outcome": "ok", "status": None, "elapsed_ms": None}]}
    assert shared["variants"][1]["attempts"] == [
        {"number": 1, "outcome": "http_error", "status": 503, "elapsed_ms": 12.3},
        {"number": 2, "outcome": "ok", "status": 200, "elapsed_ms": None}]


def test_startup_retry_that_is_not_a_dict_or_not_enabled_is_left_out() -> None:
    for bad in ("PLANTED", ["x"], {"enabled": "yes", "variants": []}, {"enabled": False}):
        assert "startup_retry" not in build_export({**OLD_REPORT, "startup_retry": bad})


def test_html_escapes_a_damaged_report_instead_of_trusting_it(tmp_path: Path) -> None:
    damaged = {**OLD_REPORT, "startup_retry": {"enabled": True, "variants": [
        {"variant": "<b>x</b>", "result": "recovered", "attempts": [{"number": 1, "outcome": "<script>", "status": "<i>", "elapsed_ms": "1"}]}]}}
    html = render_report(damaged, tmp_path)
    assert "<script>" not in html and "<i>" not in html
