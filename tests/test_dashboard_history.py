"""The dashboard lists runs, not folders: whatever else ends up in the runs folder stays on disk and out of the way."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from localhostage.dashboard.pages import split_runs
from localhostage.run_label import checked, host, result, when
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_index import make_run

HIGH = {"severity": "high", "check_id": "cors_blocked", "title": "Browser blocked a live request (CORS)"}
LOW = {"severity": "low", "check_id": "slow", "title": "Live is slower"}


def write(out: Path, name: str, **fields: object) -> None:
    run = make_run(out, name, [])
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    (run / "report.json").write_text(json.dumps({**report, **fields}), encoding="utf-8")


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    out = tmp_path / "runs"
    write(out, "20260101-100000", verdict="pass", quick_check={"path": "/search"}, config={"live_url": "https://app.example/"})
    write(out, "20260102-100000", verdict="fail", findings=[LOW, HIGH], config={"flow": "C:\\work\\checkout.flow.yaml"})
    write(out, "20260103-100000", verdict="blocked", status="blocked")
    write(out, "20260104-100000-2", verdict="incomplete", status="incomplete")
    write(out, "20260105-100000", verdict="fail", findings=[HIGH], demo={"broken": "cors_missing"})
    for name in ("qa-phase2", "qa-p10-t1"):  # screenshots, no report
        (out / name).mkdir()
        (out / name / "shot.png").write_bytes(b"png")
    write(out, "qa-p10-t4", verdict="pass")  # a readable report, but the dashboard only opens folders named like a run
    (out / "20260106-100000").mkdir()  # a run that was killed before it wrote anything
    for name, text in (("20260107-100000", "{not json"), ("20260108-100000", "[]"), ("20260109-100000", json.dumps({"config": {}, "findings": []}))):
        (out / name).mkdir()
        (out / name / "report.json").write_text(text, encoding="utf-8")
    return out


REAL = ["20260104-100000-2", "20260103-100000", "20260102-100000", "20260101-100000"]


def test_only_valid_runs_are_listed_and_none_is_lost(messy: Path) -> None:
    before = sorted(p.relative_to(messy) for p in messy.rglob("*"))
    project, demo = split_runs(messy)
    assert [r["name"] for r in project] == REAL
    assert [r["verdict"] for r in project] == ["incomplete", "blocked", "fail", "pass"]
    assert [r["name"] for r in demo] == ["20260105-100000"]
    assert sorted(p.relative_to(messy) for p in messy.rglob("*")) == before, "nothing on disk is touched"


def test_pages_show_the_same_runs_and_every_listed_run_opens(dash: Dash, messy: Path) -> None:  # noqa: F811
    home, history, demos = (dash.get(p).text for p in ("/", "/history", "/demos"))
    for page in (home, history, demos):
        assert "qa-p" not in page and "no valid report" not in page and "20260106" not in page and "20260107" not in page
    for name in REAL:
        assert f'href="/runs/{name}/overview"' in history and f'href="/runs/{name}/overview"' in home
        assert dash.get(f"/runs/{name}/overview").status_code == 200
    assert "Demo: cors_missing" in demos and "Demo: cors_missing" not in history


def test_a_row_says_what_was_checked_when_and_what_happened(dash: Dash, messy: Path) -> None:  # noqa: F811
    page = dash.get("/history").text
    for text in (">/search</a>", "app.example", "No differences found", ">Flow: checkout</a>", "Browser blocked a live request (CORS), and 1 more",
                 "One side could not be opened", "Part of the flow was not compared", "1 Jan 2026, 10:00 <"):
        assert text in page, text


def test_labels_cope_with_odd_reports() -> None:
    assert checked({"config": {}}) == "Flow"
    assert checked({"config": {"flow": "/home/me/flows/a.yml"}}) == "Flow: a"
    assert checked({"config": {"flow": "x.yaml"}, "demo": {"broken": "none"}}) == "Demo: none"
    assert host(None) == "" and host("not a url") == "not a url" and host("http://[bad") == "http://[bad"
    assert result({"verdict": "fail", "findings": ["junk", {"check_id": "x"}]}) == "x"
    assert when("2026-12-22T02:48:00") == "22 Dec 2026, 02:48" and when("soon") == "soon"
