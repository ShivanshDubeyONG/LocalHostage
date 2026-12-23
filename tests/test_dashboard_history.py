"""The dashboard lists runs, not folders: whatever else ends up in the runs folder stays on disk and out of the way."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from localhostage.dashboard.pages import by_day, short_days, split_runs, tell_apart
from localhostage.run_label import checked, describe, flow_title, host, kind, named, when
from localhostage.runs import RUN_NAME
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_index import make_run
from tests.test_run_outcome import problem
from tests.test_saved_flows import add_flow

HIGH = {"severity": "high", "check_id": "cors_blocked", "title": "Browser blocked a live request (CORS)"}
LOW = {"severity": "low", "check_id": "slow", "title": "Live is slower"}


def write(out: Path, name: str, **fields: object) -> None:
    run = make_run(out, name, [])
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    if RUN_NAME.fullmatch(name):
        report["created"] = datetime.strptime(name[:15], "%Y%m%d-%H%M%S").isoformat()  # as a real run has it
    (run / "report.json").write_text(json.dumps({**report, **fields}), encoding="utf-8")


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    out = tmp_path / "runs"
    write(out, "20260101-100000", verdict="pass", quick_check={"path": "/search"}, config={"live_url": "https://app.example/"})
    write(out, "20260102-100000", verdict="fail", findings=[LOW, HIGH],
          config={"flow": "C:\\work\\checkout.flow.yaml", "live_url": "https://shop.example"})
    write(out, "20260103-100000", verdict="blocked", status="blocked")
    write(out, "20260104-100000-2", verdict="incomplete", status="incomplete")
    write(out, "20260105-100000", verdict="fail", findings=[HIGH], demo={"broken": "cors_missing"})
    # the first demo runs did not record that they were demos
    write(out, "20251231-100000", verdict="fail", findings=[HIGH], config={"flow": "C:\\x\\localhostage\\demo_apps\\demo.flow.yaml"})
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
    assert [r["name"] for r in demo] == ["20260105-100000", "20251231-100000"]
    assert sorted(p.relative_to(messy) for p in messy.rglob("*")) == before, "nothing on disk is touched"


def test_pages_show_the_same_runs_and_every_listed_run_opens(dash: Dash, messy: Path) -> None:  # noqa: F811
    home, history, demos = (dash.get(p).text for p in ("/", "/history", "/demos"))
    for page in (home, history, demos):
        assert "qa-p" not in page and "no valid report" not in page and "20260106" not in page and "20260107" not in page
    for name in REAL:
        assert f'href="/runs/{name}/overview"' in history and f'href="/runs/{name}/overview"' in home
        assert dash.get(f"/runs/{name}/overview").status_code == 200
    assert ">Blocked by CORS</a>" in demos and "Blocked by CORS" not in history + home
    assert ">Built-in demo</a>" in demos and "20251231-100000" not in history + home


def test_a_row_says_what_was_checked_when_and_what_happened(dash: Dash, messy: Path) -> None:  # noqa: F811
    page = dash.get("/history").text
    for text in (">Search</a>", ">/search · app.example<", "No differences found", ">Checkout</a>", ">Flow · shop.example<",
                 ">Browser blocked a live request (CORS)</p>", ">1 more finding</p>", "One side could not be opened", "Part of the flow was not compared",
                 ">1 Jan</span></h2>", ">10:00<"):
        assert text in page, text
    for verdict in ("pass", "fail", "blocked", "incomplete"):
        assert page.count(f'<span class="outcome verdict-{verdict}">{verdict.capitalize()}</span>') == 1


def test_recent_runs_say_the_same_as_history_with_and_without_saved_flows(dash: Dash, messy: Path) -> None:  # noqa: F811
    alone = dash.get("/").text
    assert "Browser blocked" in alone
    add_flow(messy.parent, "localhostage.search.yaml", "search")
    home = dash.get("/").text
    recent = home[home.index('id="recent"'):home.index('id="saved"')]
    for text in (">Checkout</a>", ">Flow · shop.example<", "verdict-fail", "Browser blocked", "One side could not be opened"):
        assert text in recent, text
    assert ">20260102-100000<" not in recent, "run ids stay out of the text"


def test_a_day_says_its_year_only_when_it_is_not_this_one() -> None:
    rows = [{"day": "22 Dec 2026"}, {"day": "22 Dec 2026"}, {"day": "3 Jan 2025"}, {"day": "soon"}]
    assert [(day, len(group)) for day, group in by_day(rows, date(2026, 12, 23))] == [(("22 Dec", ""), 2), (("3 Jan", "2025"), 1), (("soon", ""), 1)]


def test_a_day_is_written_without_this_year() -> None:
    rows = [{"day": "22 Dec 2026"}, {"day": "3 Jan 2025"}, {"day": "soon"}]
    assert [r["short_day"] for r in short_days(rows, date(2026, 12, 23))] == ["22 Dec", "3 Jan 2025", "soon"]


def test_history_is_grouped_by_day_newest_first(dash: Dash, messy: Path) -> None:  # noqa: F811
    page = dash.get("/history").text
    days = [page.index(f">{d} Jan</span>") for d in (4, 3, 2, 1)]
    assert days == sorted(days)
    assert [page.index(f"/runs/{name}/overview") for name in REAL] == sorted(page.index(f"/runs/{name}/overview") for name in REAL)


def test_labels_cope_with_odd_reports() -> None:
    assert checked({"config": {}}) == "Flow"
    assert checked({"config": {"flow": "/home/me/flows/a.yml"}}) == "A"
    assert checked({"config": {"flow": "x.yaml"}, "scope": {"flow": "ask a question"}}) == "Ask a question"
    assert checked({"config": {"flow": "x.yaml"}, "demo": {"broken": "none"}}) == "Two working apps"
    assert checked({"config": {}, "demo": {"broken": "gone"}}) == "gone"
    assert kind({"config": {}, "quick_check": {"path": "/"}}) == "route" and kind({"config": {}, "quick_check": 3}) == "flow"
    assert host(None) == "" and host("not a url") == "not a url" and host("http://[bad") == "http://[bad"
    assert when("2026-12-22T02:48:00") == ("22 Dec 2026", "02:48") and when("soon") == ("soon", "")


def test_the_title_is_a_name_and_the_address_stands_under_it() -> None:
    shop = {"live_url": "https://shop.example/"}
    example = {"config": {**shop, "flow": "example.flow.yaml"}, "scope": {"flow": "example"}}
    assert describe({"config": shop, "quick_check": {"path": "/cart"}}) == ("Cart", "/cart · shop.example")
    assert describe({"config": shop, "quick_check": {"path": "/hotels/?location=Goa&check_in=2027-01-10&guests=2"}}) == ("Hotels", "/hotels/ · location=Goa +2 · shop.example")
    assert describe({"config": shop, "quick_check": {"path": "/"}}) == ("Front page", "shop.example")
    assert describe({"config": {}, "quick_check": {"path": "/"}}) == ("Front page", "")
    assert describe({"config": {**shop, "flow": "a/checkout.flow.yaml"}}) == ("Checkout", "Flow · shop.example")
    by_page = {**example, "scope": {"flow": "example", "routes": ["/search?q=rice"]}}
    assert describe(by_page) == ("Search", "/search · q=rice · Example flow · shop.example")
    assert named(by_page) == ("/search?q=rice", "Example flow"), "the run's own page keeps the route as it is"
    assert describe({**example, "scope": {"flow": "example", "routes": ["/"]}}) == ("Example flow", "shop.example")
    assert describe(example) == ("Example flow", "shop.example")
    assert describe({"config": {**shop, "flow": "flow.yaml"}}) == ("Unnamed flow", "shop.example")
    assert describe({"config": {}}) == ("Unnamed flow", "") and describe({"config": shop, "demo": {"broken": "none"}}) == ("Two working apps", "Built-in demo")
    assert checked(example) == "Example", "the run keeps its own name"


def test_a_flow_name_is_written_for_people() -> None:
    assert flow_title("hotel-search") == "Hotel search" and flow_title("ask a question") == "Ask a question"
    assert flow_title("two-step sign up") == "Two-step sign up"
    assert flow_title("flow", "check_out.flow.yaml") == "Check out", "a flow without a name is called after its file"


def test_only_a_blocked_run_without_a_reason_links_to_its_steps(dash: Dash, tmp_path: Path) -> None:  # noqa: F811
    write(tmp_path / "runs", "20260103-100000", verdict="blocked", status="blocked")
    write(tmp_path / "runs", "20260104-100000", verdict="blocked", status="blocked", problems=[problem("live", "Timeout 9ms exceeded")])
    page = dash.get("/history").text
    assert page.count("See its steps") == 1 and 'href="/runs/20260103-100000/steps">See its steps' in page
    assert ">Live did not open</p>" in page and ">Timed out</p>" in page and dash.get("/runs/20260103-100000/steps").status_code == 200


def test_rows_that_would_read_the_same_get_seconds_and_then_the_end_of_the_run_id(tmp_path: Path) -> None:
    out = tmp_path / "runs"
    shop = {"config": {"live_url": "https://shop.example"}, "verdict": "fail"}
    for name in ("20260103-100005", "20260103-100042", "20260103-100042-2", "20260103-100105"):
        write(out, name, quick_check={"path": "/cart"}, **shop)
    write(out, "20260103-100042-3", quick_check={"path": "/other"}, **shop)
    clocks = {r["name"]: r["clock"] for r in split_runs(out)[0]}
    assert clocks == {"20260103-100005": "10:00:05", "20260103-100042": "10:00:42 #1", "20260103-100042-2": "10:00:42 #2",
                      "20260103-100105": "10:01", "20260103-100042-3": "10:00"}
    undated = [{"title": "a", "context": "", "day": "soon", "clock": "", "created": "soon", "name": n} for n in ("20260103-100000", "20260103-100000-2")]
    assert [r["clock"] for r in tell_apart(undated)] == ["#1", "#2"]
