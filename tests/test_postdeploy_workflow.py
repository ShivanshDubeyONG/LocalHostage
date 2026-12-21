"""The example post-deploy workflow: its structure, and its compare step run for real on fixtures."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from test_check_ci import closed_port_url, start  # noqa: F401  (start is a fixture)

EXAMPLE = Path(__file__).parent.parent / "docs" / "examples" / "post-deploy.yml"


def load() -> dict:
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def steps() -> list[dict]:
    return load()["jobs"]["compare"]["steps"]


def step_named(name: str) -> dict:
    return next(s for s in steps() if s.get("name") == name)


def find_bash() -> str | None:
    # On Windows, plain "bash" can be the WSL launcher, so look for Git Bash first.
    for candidate in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"):
        if os.path.exists(candidate):
            return candidate
    return shutil.which("bash")


def test_trigger_is_workflow_dispatch_only() -> None:
    triggers = load()[True]  # PyYAML reads the bare key `on` as the boolean True
    assert list(triggers) == ["workflow_dispatch"]
    assert triggers["workflow_dispatch"]["inputs"]["live_url"]["required"] is True


def test_check_step_keeps_the_exit_code() -> None:
    step = step_named("Compare local and live")
    run = step["run"]
    assert "check --ci" in run and "> ci-out/summary.json" in run
    assert 'exit "$code"' in run
    assert "|| code=$?" in run
    assert "tee" not in run and "| " not in run.replace("|| ", "")  # a pipe could hide the exit code
    assert "continue-on-error" not in step
    assert "continue-on-error" not in json.dumps(load())


def test_only_the_summary_json_is_uploaded() -> None:
    step = step_named("Upload the summary")
    assert step["uses"].startswith("actions/upload-artifact@")
    assert step["if"] == "always()"
    assert step["with"]["path"] == "ci-out/summary.json"
    assert steps()[-1] == step


def test_install_is_pinned_to_one_commit_and_startup_is_a_placeholder() -> None:
    run = step_named("Install LocalHostage")["run"]
    assert re.search(r"git\+https://github\.com/ShivanshDubeyONG/LocalHostage@[0-9a-f]{40}\"", run), run
    startup = next(s for s in steps() if "start your app" in s.get("name", ""))
    assert startup["name"].startswith("PLACEHOLDER")
    assert "# PLACEHOLDER. This serves the checked-out files" in EXAMPLE.read_text(encoding="utf-8")


def test_no_provider_hook_or_secrets() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    for word in ("secrets.", "render.com", "vercel", "netlify", "heroku", "deployment_status", "workflow_run"):
        assert word not in text.lower(), word


def run_compare_step(tmp_path: Path, local: str, live: str, path: str = "/") -> subprocess.CompletedProcess[str]:
    bash = find_bash()
    if bash is None:
        pytest.skip("no bash available")
    env = {
        **os.environ,
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        "LOCAL_URL": local, "LIVE_URL": live, "CHECK_PATH": path,
        "RUNNER_TEMP": str(tmp_path / "runner-temp"),
        "MSYS_NO_PATHCONV": "1",
    }
    script = tmp_path / "step.sh"
    script.write_text(step_named("Compare local and live")["run"], encoding="utf-8", newline="\n")
    # same flags GitHub uses for `shell: bash`
    return subprocess.run(
        [bash, "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        capture_output=True, text=True, timeout=240, cwd=tmp_path, env=env,
    )


def summary(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "ci-out" / "summary.json").read_text(encoding="utf-8"))


@pytest.mark.browser
def test_success_exits_0_and_saves_the_summary(tmp_path: Path, start) -> None:  # noqa: F811
    proc = run_compare_step(tmp_path, start(), start())
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert summary(tmp_path)["verdict"] == "pass"
    assert "localhostage exit code: 0" in proc.stdout


@pytest.mark.browser
def test_findings_still_exit_1_after_the_summary_is_saved(tmp_path: Path, start) -> None:  # noqa: F811
    proc = run_compare_step(tmp_path, start(), start(status=500))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    data = summary(tmp_path)
    assert data["verdict"] == "fail" and data["exit_code"] == 1
    assert "localhostage exit code: 1" in proc.stdout


@pytest.mark.browser
def test_blocked_run_still_exits_2_after_the_summary_is_saved(tmp_path: Path, start) -> None:  # noqa: F811
    proc = run_compare_step(tmp_path, start(), closed_port_url())
    assert proc.returncode == 2, proc.stdout + proc.stderr
    data = summary(tmp_path)
    assert data["verdict"] == "blocked" and data["exit_code"] == 2


def test_invalid_input_exits_2_without_a_browser(tmp_path: Path) -> None:
    proc = run_compare_step(tmp_path, "not a url", "also not a url")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert summary(tmp_path)["exit_code"] == 2
