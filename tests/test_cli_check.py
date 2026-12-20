import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from localhostage import cli
from localhostage.demo_apps.harness import running_app

FLOW = Path(__file__).parent.parent / "flows" / "example.flow.yaml"


def write_config(tmp_path: Path, local: str, live: str, extra: str = "") -> str:
    path = tmp_path / "localhostage.yaml"
    path.write_text(
        f"local_url: {local}\nlive_url: {live}\nflow: {FLOW}\n{extra}", encoding="utf-8"
    )
    return str(path)


def load_report(out: Path) -> dict:
    reports = list(out.glob("*/report.json"))
    assert len(reports) == 1
    return json.loads(reports[0].read_text(encoding="utf-8"))


@pytest.mark.browser
def test_check_good_exits_0_and_writes_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "runs"
    with running_app("good") as local, running_app("good") as live:
        config = write_config(tmp_path, local.frontend, live.frontend)
        code = cli.main(["check", "--config", config, "--out", str(out)])
    assert code == 0
    assert "Report written to" in capsys.readouterr().out
    report = load_report(out)
    assert report["verdict"] == "pass"
    assert report["config"]["live_url"] == live.frontend
    assert [r["variant"] for r in report["runs"]] == ["a", "b"]
    assert all(r["local"]["ok"] and r["live"]["ok"] for r in report["runs"])
    assert not any(f["severity"] in ("high", "medium") for f in report["findings"])


@pytest.mark.browser
def test_check_wrong_host_exits_1_and_reports_finding(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "runs"
    with running_app("good") as local, running_app("wrong_host") as live:
        extra = f"expected_api_host: {urlsplit(live.api).netloc}\nlive_is_remote: false\n"
        config = write_config(tmp_path, local.frontend, live.frontend, extra)
        code = cli.main(["check", "--config", config, "--out", str(out)])
    assert code == 1
    assert "wrong_api_host" in capsys.readouterr().out
    report = load_report(out)
    assert report["verdict"] == "fail"
    assert "wrong_api_host" in [f["check_id"] for f in report["findings"]]
    first = report["findings"][0]
    assert {"check_id", "severity", "evidence", "suggested_fix"} <= set(first)


def test_check_bad_config_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = tmp_path / "bad.yaml"
    config.write_text("local_url: nope\n", encoding="utf-8")
    code = cli.main(["check", "--config", str(config), "--out", str(tmp_path / "runs")])
    assert code == 2
    assert "error:" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


@pytest.mark.browser
def test_check_unreachable_live_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = write_config(tmp_path, "http://127.0.0.1:9", "http://127.0.0.1:9")
    code = cli.main(["check", "--config", config, "--out", str(tmp_path / "runs")])
    assert code == 2
    assert "error:" in capsys.readouterr().err
