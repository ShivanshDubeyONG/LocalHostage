import json
from pathlib import Path

import pytest

from localhostage import cli
from localhostage.index_html import build_rows, render_index, write_index


def make_run(out: Path, name: str, findings: list[dict], verdict: str = "fail", html: bool = True) -> Path:
    run = out / name
    run.mkdir(parents=True)
    report = {"created": "2026-01-01T10:00:00", "verdict": verdict, "config": {}, "findings": findings}
    (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
    if html:
        (run / "report.html").write_text("<html>report</html>", encoding="utf-8")
    return run


def test_rows_are_newest_first_with_counts_and_link(tmp_path: Path) -> None:
    make_run(tmp_path, "20260101-100000", [], verdict="pass")
    make_run(tmp_path, "20260102-100000", [{"severity": "high"}, {"severity": "high"}, {"severity": "low"}])
    rows = build_rows(tmp_path)
    assert [r["name"] for r in rows] == ["20260102-100000", "20260101-100000"]
    assert rows[0]["verdict"] == "fail"
    assert rows[0]["total"] == 3
    assert rows[0]["counts"] == "2 high, 1 low"
    assert rows[0]["link"] == "20260102-100000/report.html"
    assert rows[1]["verdict"] == "pass" and rows[1]["total"] == 0


def test_corrupt_missing_and_html_less_runs_do_not_crash(tmp_path: Path) -> None:
    make_run(tmp_path, "20260101-100000", [], html=False)
    (tmp_path / "20260102-100000").mkdir()
    corrupt = tmp_path / "20260103-100000"
    corrupt.mkdir()
    (corrupt / "report.json").write_text("{not json", encoding="utf-8")
    (corrupt / "report.html").write_text("x", encoding="utf-8")
    rows = {r["name"]: r for r in build_rows(tmp_path)}
    assert len(rows) == 3
    assert rows["20260101-100000"]["readable"] and rows["20260101-100000"]["link"] == ""
    assert not rows["20260102-100000"]["readable"]
    assert not rows["20260103-100000"]["readable"] and rows["20260103-100000"]["link"]
    html = render_index(tmp_path)
    assert "no valid report.json" in html
    assert "no report.html" in html


def test_missing_runs_folder_gives_empty_page(tmp_path: Path) -> None:
    html = render_index(tmp_path / "nope")
    assert "No runs yet" in html


def test_index_escapes_run_names(tmp_path: Path) -> None:
    make_run(tmp_path, "a&b", [])
    html = render_index(tmp_path)
    assert "a&amp;b" in html and "a&b<" not in html


def test_write_index_creates_file(tmp_path: Path) -> None:
    make_run(tmp_path, "20260101-100000", [])
    path = write_index(tmp_path)
    assert path == tmp_path / "index.html"
    assert 'href="20260101-100000/report.html"' in path.read_text(encoding="utf-8")


def test_check_and_retest_regenerate_the_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import localhostage.check_cmd as check_cmd
    import localhostage.retest as retest
    from localhostage.config import Config

    out = tmp_path / "runs"
    previous = make_run(out, "20260101-100000", [])
    new = out / "20260102-100000"

    def fake_pipeline(cfg: Config, out_dir: str, config_path: str = "", timeout_s: float = 10.0, demo: str | None = None, *_: object, **__: object) -> tuple[list, dict, Path]:
        new.mkdir()
        report = {"created": "2026-01-02T10:00:00", "verdict": "pass", "config": {}, "findings": [], "runs": []}
        (new / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return [], report, new / "report.json"

    cfg = Config(local_url="http://localhost:1", live_url="http://localhost:2", flow="f.yaml")
    monkeypatch.setattr(check_cmd, "load_config", lambda path: cfg)
    monkeypatch.setattr(check_cmd, "run_pipeline", fake_pipeline)
    assert check_cmd.run_check("x.yaml", str(out)) == 0
    assert "20260102-100000/report.html" in (out / "index.html").read_text(encoding="utf-8")

    (out / "index.html").unlink()
    new_files = list(new.iterdir())
    for f in new_files:
        f.unlink()
    new.rmdir()
    monkeypatch.setattr(retest, "run_pipeline", fake_pipeline)
    monkeypatch.setattr(retest, "config_from_dict", lambda d: cfg)
    assert retest.run_retest(str(previous), None) == 0
    text = (out / "index.html").read_text(encoding="utf-8")
    assert "20260102-100000" in text and "20260101-100000" in text
    assert cli.build_parser().parse_args(["serve"]).port == 8000
