"""Run the real CLI (`python -m localhostage check`) in a subprocess against each gallery app."""
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.demo import BROKEN
from test_gallery import FLOW

SERIOUS = {"high", "medium"}


def run_cli(app: str, work: Path) -> tuple[subprocess.CompletedProcess[str], dict]:
    with running_app("good") as local, running_app(app) as live:
        config = work / "localhostage.yaml"
        config.write_text(
            "\n".join([
                f"local_url: {local.frontend}",
                f"live_url: {live.frontend}",
                f"flow: {FLOW.as_posix()}",
                f"expected_api_host: {urlsplit(live.api).netloc}",
                # localhost_baked is about a deployed site but runs on loopback here
                f"live_is_remote: {'true' if app == 'localhost_baked' else 'false'}",
            ]),
            encoding="utf-8",
        )
        out = work / "runs"
        proc = subprocess.run(
            [sys.executable, "-m", "localhostage", "check", "--config", str(config), "--out", str(out)],
            capture_output=True, text=True, timeout=180,
        )
    reports = list(out.glob("*/report.json"))
    assert len(reports) == 1, f"expected one report.json, got {reports}\nstderr: {proc.stderr}"
    return proc, json.loads(reports[0].read_text(encoding="utf-8"))


@pytest.mark.browser
@pytest.mark.parametrize("app,check_id", BROKEN.items())
def test_cli_flags_broken_app(app: str, check_id: str, tmp_path: Path) -> None:
    proc, report = run_cli(app, tmp_path)
    ids = [f["check_id"] for f in report["findings"]]
    assert check_id in ids, f"{app}: expected {check_id}, got {ids}\nstderr: {proc.stderr}"
    assert "check_crashed" not in ids
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert report["verdict"] != "pass"
    assert (tmp_path / "runs" / "index.html").exists()


@pytest.mark.browser
def test_cli_good_app_exits_zero(tmp_path: Path) -> None:
    proc, report = run_cli("good", tmp_path)
    serious = [f["check_id"] for f in report["findings"] if f["severity"] in SERIOUS]
    assert serious == []
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_module_entry_point_prints_version() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "localhostage", "--version"], capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0
    assert "localhostage" in proc.stdout
