"""localhostage export: allowlisted output, verdicts preserved, planted secrets never printed.

The reports below copy the field names of real report.json files made by `demo` and `check`.
All secrets are fake.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from localhostage.cli import main
from localhostage.export_cmd import KNOWN_CHECK_IDS, SCHEMA_VERSION

SECRETS = [
    "SECRET-url-host.invalid", "SECRET-header-token", "SECRET-input-value", "SECRET-body-text",
    "SECRET-console-line", "SECRET-path-C-Users-fake", "SECRET-request-id", "SECRET-screenshot.png",
    "SECRET-replay-step", "SECRET-free-text", "SECRET-variant-name", "SECRET-capture-value",
    "SECRET-masks", "SECRET-scan-error", "SECRET-route",
]


def _side(url: str, ok: bool = True, failed: str = "") -> dict[str, Any]:
    return {
        "url": url, "ok": ok, "steps": 2, "failed_step": failed, "requests": 4,
        "console_messages": 3, "page_errors": 1, "captures": {"answer": "SECRET-capture-value"},
    }


def _finding(check_id: str = "document_http_error", severity: str = "high", status: Any = 502) -> dict[str, Any]:
    evidence = [
        {"kind": "request", "detail": "SECRET-body-text x-request-id SECRET-request-id", "side": side,
         "ref": "https://SECRET-url-host.invalid/?key=SECRET-header-token", "variant": "SECRET-variant-name",
         "step_index": 0, "status": status}
        for side in ("local", "live")
    ]
    return {
        "check_id": check_id, "title": "SECRET-free-text", "severity": severity, "confidence": "high",
        "summary": "SECRET-console-line", "evidence": evidence, "suggested_fix": "open SECRET-path-C-Users-fake",
    }


def _report(verdict: str = "fail", state: str = "complete", findings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    browser = {"complete": "ran", "incomplete": "incomplete", "blocked": "blocked"}[state]
    return {
        "created": "2026-01-01T00:00:00",
        "verdict": verdict,
        "status": state,
        "problems": ["SECRET-free-text"],
        "config": {"local_url": "http://SECRET-url-host.invalid", "masks": ["SECRET-masks"],
                   "headers": {"Authorization": "SECRET-header-token"}, "flow": "C:/SECRET-path-C-Users-fake/f.yaml"},
        "findings": findings if findings is not None else [],
        "runs": [{"variant": "SECRET-variant-name", "local": _side("http://SECRET-url-host.invalid"),
                  "live": _side("http://SECRET-url-host.invalid", ok=False, failed="step 2 (fill): SECRET-input-value")}],
        "checks": [
            {"name": "browser comparison", "state": browser, "detail": "SECRET-free-text"},
            {"name": "static scan", "state": "skipped", "detail": "SECRET-scan-error"},
        ],
        "scope": {
            "kind": "flow", "routes": ["/SECRET-route", "/two"], "interactions": 3, "variants": 1, "planned_steps": 5,
            "summary": "SECRET-free-text", "outside": "SECRET-free-text", "skipped": ["SECRET-free-text"],
        },
        "demo": {"broken": "SECRET-replay-step"},
        "quick_check": {"path": "/SECRET-route"},
    }


def _export(tmp_path: Path, report: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (run_dir / "screenshot.png").write_bytes(b"SECRET-screenshot.png")
    code = main(["export", str(run_dir), "--format", "json"])
    out = capsys.readouterr()
    return code, out.out, out.err


def _assert_no_secrets(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text
    assert "SECRET" not in text and "invalid" not in text and "C:/" not in text


def test_fail_report_keeps_ids_severities_statuses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _export(tmp_path, _report("fail", findings=[_finding()]), capsys)
    data = json.loads(out)
    assert code == 0
    assert data["schema_version"] == SCHEMA_VERSION and data["verdict"] == "fail"
    assert data["coverage"] == {"kind": "flow", "routes": 2, "interactions": 3, "variants": 1, "planned_steps": 5}
    assert data["findings"] == [{
        "check_id": "document_http_error", "severity": "high",
        "http_statuses": [{"side": "local", "status": 502}, {"side": "live", "status": 502}],
    }]
    assert data["check_states"] == [{"name": "browser comparison", "state": "ran"}, {"name": "static scan", "state": "skipped"}]
    assert data["runs"][0]["live"] == {"ok": False, "steps": 2, "requests": 4, "console_messages": 3, "page_errors": 1}
    assert "variant" not in data["runs"][0]
    _assert_no_secrets(out)


def test_pass_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _export(tmp_path, _report("pass"), capsys)
    data = json.loads(out)
    assert code == 0 and data["verdict"] == "pass" and data["findings"] == []
    _assert_no_secrets(out)


def test_blocked_verdict_is_kept_and_exit_is_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _export(tmp_path, _report("blocked", "blocked"), capsys)
    data = json.loads(out)
    assert code == 0 and data["verdict"] == "blocked"
    assert data["check_states"][0] == {"name": "browser comparison", "state": "blocked"}
    _assert_no_secrets(out)


def test_incomplete_verdict_is_kept_and_exit_is_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _export(tmp_path, _report("incomplete", "incomplete", [_finding("flow_step_failed", "low", None)]), capsys)
    data = json.loads(out)
    assert code == 0 and data["verdict"] == "incomplete"
    assert data["check_states"][0]["state"] == "incomplete"
    assert data["findings"][0]["http_statuses"] == []
    _assert_no_secrets(out)


def test_legacy_report_without_newer_fields(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    legacy = {
        "created": "2025-01-01T00:00:00", "verdict": "fail", "config": {"local_url": "http://SECRET-url-host.invalid"},
        "findings": [{"check_id": "wrong_api_host", "title": "SECRET-free-text", "severity": "high", "confidence": "high",
                      "summary": "SECRET-body-text", "evidence": [{"kind": "bundle", "detail": "SECRET-console-line", "side": "live", "ref": "SECRET-path-C-Users-fake"}]}],
        "runs": [{"variant": "SECRET-variant-name", "local": {"url": "SECRET-url-host.invalid", "ok": True}, "live": {"ok": True}}],
    }
    code, out, _ = _export(tmp_path, legacy, capsys)
    data = json.loads(out)
    assert code == 0 and data["verdict"] == "fail"
    assert data["coverage"] is None and data["check_states"] == []
    assert data["findings"] == [{"check_id": "wrong_api_host", "severity": "high", "http_statuses": []}]
    assert data["runs"][0]["local"]["steps"] is None
    _assert_no_secrets(out)


def test_unknown_and_malformed_values_never_pass_through(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = _report("fail", findings=[_finding("SECRET-free-text", "SECRET-free-text", "SECRET-free-text"), _finding(status=True)])
    report["scope"]["interactions"] = "SECRET-free-text"
    report["checks"].append({"name": "SECRET-free-text", "state": "ran"})
    code, out, _ = _export(tmp_path, report, capsys)
    data = json.loads(out)
    assert code == 0
    assert data["findings"][0] == {"check_id": "unknown", "severity": None, "http_statuses": []}
    assert data["findings"][1]["http_statuses"] == []
    assert data["coverage"]["interactions"] is None and len(data["check_states"]) == 2
    _assert_no_secrets(out)


def test_unknown_verdict_fails_plainly(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = _export(tmp_path, _report("SECRET-free-text"), capsys)
    assert code == 2 and out == ""
    assert err.startswith("error:") and "SECRET" not in err


def test_missing_and_broken_reports_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["export", str(tmp_path / "nowhere")]) == 2
    assert "report.json" in capsys.readouterr().err
    (tmp_path / "report.json").write_text("{not json", encoding="utf-8")
    assert main(["export", str(tmp_path)]) == 2
    err = capsys.readouterr()
    assert err.out == "" and "error:" in err.err


def test_unsupported_format_is_rejected_by_argparse(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["export", str(tmp_path), "--format", "xml"])
    assert stop.value.code == 2


def test_export_does_not_touch_the_run_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _export(tmp_path, _report("fail", findings=[_finding()]), capsys)
    before = {p.name: p.read_bytes() for p in (tmp_path / "run").iterdir()}
    main(["export", str(tmp_path / "run")])
    assert {p.name: p.read_bytes() for p in (tmp_path / "run").iterdir()} == before


def test_known_check_ids_match_the_source() -> None:
    src = Path(__file__).resolve().parent.parent / "src" / "localhostage"
    found = {m for p in src.rglob("*.py") for m in re.findall(r'check_id="([a-z_]+)"', p.read_text(encoding="utf-8"))}
    assert found == set(KNOWN_CHECK_IDS)
