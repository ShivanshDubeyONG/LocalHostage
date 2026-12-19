from pathlib import Path

import pytest

from localhostage import cli
from localhostage.runs import list_run_dirs
from tests.test_retest import finding, make_run


def test_history_lists_runs_with_verdict_and_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    low = finding("b", "u")
    low["severity"] = "low"
    make_run(tmp_path, "20260101-100000", [finding("a", "u"), low])
    run2 = make_run(tmp_path, "20260102-100000", [])
    (run2 / "report.json").write_text(
        '{"created": "2026-01-02T10:00:00", "verdict": "pass", "config": {}, "findings": []}', encoding="utf-8"
    )
    assert cli.main(["history", "--out", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "2026-01-01 10:00:00" in lines[1] and "fail" in lines[1]
    assert "2 (1 high, 1 low)" in lines[1]
    assert "pass" in lines[2] and "0 (none)" in lines[2]


def test_history_marks_corrupt_run_and_keeps_going(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "20260101-100000"
    bad.mkdir()
    (bad / "report.json").write_text("oops", encoding="utf-8")
    make_run(tmp_path, "20260102-100000", [])
    assert cli.main(["history", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "unreadable" in out and "20260102-100000" in out


def test_history_empty_or_missing_folder_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["history", "--out", str(tmp_path)]) == 2
    assert cli.main(["history", "--out", str(tmp_path / "nope")]) == 2
    assert capsys.readouterr().err.count("error:") == 2


def test_run_dirs_sort_by_time_then_counter(tmp_path: Path) -> None:
    for name in ("20260101-100000-10", "20260101-100000-2", "20260101-100000", "20251231-235959"):
        (tmp_path / name).mkdir()
    assert [d.name for d in list_run_dirs(tmp_path)] == [
        "20251231-235959", "20260101-100000", "20260101-100000-2", "20260101-100000-10",
    ]
