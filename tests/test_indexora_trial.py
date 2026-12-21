"""The manual Indexora trial: its flow and config load, the flow is read-only, and the workflow keeps the check's exit code."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from localhostage.config import load_config
from localhostage.flow import load_flow

ROOT = Path(__file__).parent.parent
TRIAL = ROOT / "trials" / "indexora"
WORKFLOW = ROOT / ".github" / "workflows" / "indexora-trial.yml"
ROW = 'table:has(th:text-is("Algorithm")):has(th:text-is("Median Latency")) tbody tr td'


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def step(name: str) -> dict:
    return next(s for s in workflow()["jobs"]["trial"]["steps"] if s.get("name") == name)


def test_config_and_flow_load() -> None:
    cfg = load_config(str(TRIAL / "localhostage.yaml"))
    assert cfg.local_url == "http://127.0.0.1:10000" and cfg.live_url == "https://indexora.onrender.com"
    flow = load_flow(TRIAL / cfg.flow)
    assert [s.kind for s in flow.steps] == ["goto", "wait_for", "click", "wait_for", "click", "wait_for", "expect_text"]


def test_flow_is_read_only_and_waits_for_a_data_row() -> None:
    flow = load_flow(TRIAL / "benchmark-sift.flow.yaml")
    assert not [s for s in flow.steps if s.kind in ("fill", "press")]
    clicks = [s.args["value"] for s in flow.steps if s.kind == "click"]
    assert clicks == ['button[title="Benchmark Studio"]', 'button:has-text("SIFT-100K Verified Evidence")']
    assert flow.steps[5].args["value"] == ROW  # a td in tbody: an empty table or the loading text never matches
    assert flow.steps[6].args["text"] == " ms"


def test_workflow_is_manual_and_pinned() -> None:
    data = workflow()
    assert list(data[True]) == ["workflow_dispatch"]  # PyYAML reads the key `on` as True
    env = data["jobs"]["trial"]["env"]
    assert re.fullmatch(r"[0-9a-f]{40}", env["LOCALHOSTAGE_REV"]) and re.fullmatch(r"[0-9a-f]{40}", env["INDEXORA_REV"])
    assert "@$LOCALHOSTAGE_REV" in step("Install LocalHostage at the pinned revision")["run"]
    assert step("Check out Indexora at the pinned revision")["with"]["ref"] == "${{ env.INDEXORA_REV }}"


def test_exit_code_is_kept_and_only_the_summary_is_uploaded() -> None:
    run = step("Compare baseline and live (check --ci)")["run"]
    assert "check --ci" in run and "> ci-out/summary.json || code=$?" in run and run.rstrip().endswith('exit "$code"')
    assert "continue-on-error" not in WORKFLOW.read_text(encoding="utf-8")
    upload = step("Upload the summary")
    assert upload["with"]["path"] == "ci-out/summary.json"
    uploads = [s for s in workflow()["jobs"]["trial"]["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")]
    assert uploads == [upload]


def test_baseline_failures_are_reported_separately() -> None:
    assert "Baseline build failed" in step("Build the baseline (Indexora build.sh)")["run"]
    start = step("Start the baseline and wait until it is ready")["run"]
    assert "seq 1 90" in start and "Baseline startup failed" in start
