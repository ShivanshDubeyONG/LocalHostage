import json
from pathlib import Path

import pytest

from localhostage import cli
from localhostage.config import ConfigError, FallbackSignal, config_from_dict, parse_config
from localhostage.retest import diff_findings, finding_key
from localhostage.demo_apps import harness
from localhostage.demo_apps.harness import GoodApiHandler, running_app
from tests.test_cli_check import write_config


def finding(check_id: str, *refs: str, detail: str = "x") -> dict:
    return {
        "check_id": check_id,
        "title": check_id,
        "severity": "high",
        "evidence": [{"kind": "request", "detail": detail, "side": "live", "ref": r} for r in refs],
    }


def make_run(out: Path, name: str, findings: list[dict], config: dict | None = None) -> Path:
    run = out / name
    run.mkdir(parents=True)
    report = {"created": "2026-01-01T10:00:00", "verdict": "fail", "config": config or {}, "findings": findings}
    (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return run


def test_key_ignores_evidence_text_and_ref_order() -> None:
    a = finding("http_error_status", "http://h/b", "http://h/a", detail="took 120 ms")
    b = finding("http_error_status", "http://h/a", "http://h/b", detail="took 480 ms")
    assert finding_key(a) == finding_key(b)


def test_diff_groups_fixed_still_and_new() -> None:
    before = [finding("a", "u1"), finding("b", "u2")]
    after = [finding("b", "u2"), finding("c", "u3")]
    diff = diff_findings(before, after)
    assert [f["check_id"] for f in diff["fixed"]] == ["a"]
    assert [f["check_id"] for f in diff["still present"]] == ["b"]
    assert [f["check_id"] for f in diff["new"]] == ["c"]


def test_same_check_on_another_url_is_new_not_still_present() -> None:
    diff = diff_findings([finding("http_error_status", "u1")], [finding("http_error_status", "u2")])
    assert len(diff["fixed"]) == 1 and len(diff["new"]) == 1 and not diff["still present"]


def test_config_from_dict_rebuilds_fallback_signal() -> None:
    cfg = parse_config({
        "local_url": "http://127.0.0.1:1", "live_url": "http://127.0.0.1:2", "flow": "f.yaml",
        "masks": ["\\d+"], "fallback_signal": {"json_field": "source", "value": "cache"},
    })
    from dataclasses import asdict
    rebuilt = config_from_dict(json.loads(json.dumps(asdict(cfg))))
    assert rebuilt == cfg
    assert rebuilt.fallback_signal == FallbackSignal("json_field", "source", "cache")


def test_config_from_dict_missing_key_is_config_error() -> None:
    with pytest.raises(ConfigError):
        config_from_dict({"local_url": "http://x"})


def test_retest_empty_runs_folder_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "runs").mkdir()
    assert cli.main(["retest", "--out", str(tmp_path / "runs")]) == 2
    assert "No runs found" in capsys.readouterr().err


def test_retest_missing_runs_folder_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["retest", "--out", str(tmp_path / "nope")]) == 2
    assert "error:" in capsys.readouterr().err


def test_retest_corrupt_report_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = tmp_path / "20260101-100000"
    run.mkdir()
    (run / "report.json").write_text("{not json", encoding="utf-8")
    assert cli.main(["retest", str(run)]) == 2
    assert "Cannot read" in capsys.readouterr().err


def test_retest_folder_without_report_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["retest", str(tmp_path)]) == 2
    assert "report.json" in capsys.readouterr().err


def test_retest_report_with_damaged_config_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = make_run(tmp_path, "20260101-100000", [], config={"local_url": "http://x"})
    assert cli.main(["retest", str(run)]) == 2
    assert "damaged" in capsys.readouterr().err


def test_old_report_without_demo_field_still_loads(tmp_path: Path) -> None:
    from localhostage.runs import load_report
    run = make_run(tmp_path, "20260101-100000", [])
    assert "demo" not in load_report(str(run))


def test_ports_are_ignored_only_for_demo_runs() -> None:
    a = finding("wrong_api_host", "http://localhost:1111/answer?q=x")
    b = finding("wrong_api_host", "http://localhost:2222/answer?q=x")
    assert len(diff_findings([a], [b])["still present"]) == 0
    assert len(diff_findings([a], [b], ignore_ports=True)["still present"]) == 1


def test_build_report_records_demo_only_when_given() -> None:
    from datetime import datetime
    from localhostage.config import Config
    from localhostage.report import build_report
    cfg = Config(local_url="http://a", live_url="http://b", flow="f.yaml")
    assert "demo" not in build_report(cfg, [], [], datetime.now())
    assert build_report(cfg, [], [], datetime.now(), "wrong_host")["demo"] == {"broken": "wrong_host"}


def test_retest_demo_run_with_unknown_app_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = make_run(tmp_path, "20260101-100000", [])
    data = json.loads((run / "report.json").read_text(encoding="utf-8"))
    data["demo"] = {"broken": "nope"}
    (run / "report.json").write_text(json.dumps(data), encoding="utf-8")
    assert cli.main(["retest", str(run)]) == 2
    assert "nope" in capsys.readouterr().err


@pytest.mark.browser
def test_retest_after_demo_wrong_host_still_present(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "runs"
    assert cli.main(["demo", "--broken", "wrong_host", "--out", str(out)]) == 1
    capsys.readouterr()
    first = json.loads(next(out.glob("*/report.json")).read_text(encoding="utf-8"))
    assert first["demo"] == {"broken": "wrong_host"}

    assert cli.main(["retest", "--out", str(out)]) == 1
    text = capsys.readouterr().out
    still = text.split("Still present (")[1].split("New (")[0]
    assert "wrong_api_host" in still
    assert "Fixed (0)" in text and "New (0)" in text
    assert len(list(out.glob("*/report.json"))) == 2


class SwitchableApiHandler(GoodApiHandler):
    """Fails every request with a 500 while `broken` is set, like good otherwise."""

    broken = True

    def do_GET(self) -> None:
        if SwitchableApiHandler.broken:
            self.send_json({"error": "internal error"}, 500)
        else:
            super().do_GET()


@pytest.mark.browser
def test_retest_reports_fixed_after_the_fixture_is_repaired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(harness.API_HANDLERS, "switchable", SwitchableApiHandler)
    monkeypatch.setitem(harness.FRONTEND_DIRS, "switchable", "good")
    out = tmp_path / "runs"
    SwitchableApiHandler.broken = True
    with running_app("good") as local, running_app("switchable") as live:
        config = write_config(tmp_path, local.frontend, live.frontend)
        assert cli.main(["check", "--config", config, "--out", str(out)]) == 1
        first = capsys.readouterr().out
        assert "http_error_status" in first

        SwitchableApiHandler.broken = False
        # retest has no --config: everything comes from the stored report.json
        code = cli.main(["retest", "--out", str(out)])
    SwitchableApiHandler.broken = True
    text = capsys.readouterr().out
    assert code == 0
    fixed = text.split("Fixed (")[1].split("Still present")[0]
    assert "http_error_status" in fixed
    assert "New (0)" in text
    assert len(list(out.glob("*/report.json"))) == 2
    newest = sorted(out.glob("*/report.html"))[-1].read_text(encoding="utf-8")
    assert "Fixed (1)" in newest and "New (0)" in newest

    cli.main(["history", "--out", str(out)])
    history = capsys.readouterr().out
    assert history.count("fail") == 1 and history.count("pass") == 1
