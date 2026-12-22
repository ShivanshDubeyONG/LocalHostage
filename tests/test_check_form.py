"""What the New check form accepts. Only strings are handled here: no address in this file is ever opened."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from localhostage.config import ConfigError
from localhostage.dashboard import server as server_module
from localhostage.dashboard.check_form import FormError, normalize_target, read_check, recorded_check, refill
from localhostage.flow import Flow
from localhostage.quick_check import check_target, quick_flow
from localhostage.replay import save_replay
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_dashboard_history import write

SHOP = {"local_url": "http://localhost:5173", "live_url": "https://shop.example"}


@pytest.mark.parametrize("typed, target", [
    ("localhost:5173", "http://localhost:5173"), ("127.0.0.1:8001", "http://127.0.0.1:8001"), ("[::1]:5173", "http://[::1]:5173"),
    ("  LOCALHOST:3000/ ", "http://localhost:3000"), ("my-app.onrender.com", "https://my-app.onrender.com"), ("My-App.example.com/", "https://my-app.example.com"),
    ("http://localhost:5173", "http://localhost:5173"), ("https://localhost:5173", "https://localhost:5173"), ("http://my-app.example.com", "http://my-app.example.com"),
    ("http://192.168.1.9:3000", "http://192.168.1.9:3000"), ("http://web_1:3000", "http://web_1:3000"),
])
def test_a_scheme_is_kept_or_added_when_there_is_only_one_answer(typed: str, target: str) -> None:
    assert normalize_target(typed) == target


@pytest.mark.parametrize("typed, message", [
    ("", "Enter an address"), ("   ", "Enter an address"), ("my app.com", "Remove the space"),
    ("myserver", "Add http"), ("myserver:3000", "Add http"), ("192.168.1.9:3000", "Add http"), ("0.0.0.0:3000", "Add http"),
    ("my-app.com:8443", "Add http"), ("printer.local", "Add http"), ("app.localhost:3000", "Add http"),
    ("ftp://a.com", "not ftp:"), ("javascript:alert(1)", "not javascript:"), ("file:///c:/x", "not file:"), ("mailto:a@b.com", "not mailto:"),
    ("http://me:pw@a.com", "Remove the user name"), ("me@a.com", "Remove the user name"),
    ("http://", "not a valid address"), ("http://[::1", "not a valid address"), ("http://a..b", "not a valid address"), ("http://-a.com", "not a valid address"),
    ("http://999.1.1.1", "not a valid address"), ("http://localhost:abc", "not a valid address"), ("//a.com", "not a valid address"),
    ("http://localhost:99999", "port"), ("localhost:" + "9" * 5000, "not a valid address"), ("localhost:0", "port"),
    ("localhost:5173/search?q=1", "Move /search?q=1 to the Route field"), ("http://a.com?x=1", "Move ?x=1"), ("a.com#top", "Move #top"),
])
def test_anything_else_says_what_to_change(typed: str, message: str) -> None:
    with pytest.raises(ConfigError, match=None) as e:
        normalize_target(typed)
    assert message in str(e.value) and "pw" not in str(e.value) and "--" not in str(e.value)


def test_the_command_line_still_asks_for_full_urls() -> None:
    for bare in ("localhost:5173", "my-app.onrender.com"):
        with pytest.raises(ConfigError, match="--local must be a full URL"):
            check_target("--local", bare)


def test_every_field_gets_its_own_message() -> None:
    with pytest.raises(FormError) as e:
        read_check({"local": "", "live": "myserver", "path": "search", "timeout": "999"})
    assert list(e.value.fields) == ["local", "live", "path", "timeout"]
    with pytest.raises(FormError) as e:
        read_check({"local": "localhost:1", "live": "http://LOCALHOST:1/", "path": "/", "timeout": ""})
    assert "same address" in e.value.fields["live"]
    check = read_check({"local": "localhost:1", "live": "a.com", "path": "/x?q=1#top", "timeout": "5"})
    assert (check.local, check.live, check.path, check.timeout) == ("http://localhost:1", "https://a.com", "/x?q=1#top", 5.0)


def test_the_run_gets_and_shows_the_normalized_targets(dash: Dash, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    used = []

    def fake_work(out: str, local: str, live: str, path: str, timeout: float, progress: object):  # noqa: ANN202
        used.append((local, live, path, timeout))
        return lambda: Path("none") / "report.json"
    monkeypatch.setattr(server_module, "quick_check_work", fake_work)
    r = dash.post("/check", {"local": " localhost:5173 ", "live": "my-app.onrender.com", "path": "/search?q=rice", "timeout": "5"})
    assert r.status_code == 303 and used == [("http://localhost:5173", "https://my-app.onrender.com", "/search?q=rice", 5.0)]
    job = dash.server.jobs.jobs[r.headers["location"].split("/")[-1]]
    assert job.details == {"local": "http://localhost:5173", "live": "https://my-app.onrender.com", "path": "/search?q=rice", "timeout": "5"}


def test_a_wrong_field_is_marked_and_keeps_what_was_typed(dash: Dash) -> None:  # noqa: F811
    r = dash.post("/check", {"local": "http://[::1", "live": "myserver:3000", "path": "/", "timeout": "30"})  # the first one used to end in no answer
    assert r.status_code == 400 and 'value="http://[::1"' in r.text and 'value="myserver:3000"' in r.text
    assert r.text.count('aria-invalid="true"') == 2 and r.text.count(" autofocus") == 1
    assert 'aria-describedby="local-wrong" autofocus' in r.text and 'id="live-wrong">Add http' in r.text
    assert dash.server.jobs.jobs == {} and '<body class="dash page-new">' in r.text, "nothing starts and the entrance does not play again"


@pytest.mark.parametrize("fields, usable", [
    ({"config": SHOP, "quick_check": {"path": "/cart"}}, True),
    ({"config": SHOP}, False),  # a flow
    ({"config": SHOP, "quick_check": {"path": "/cart"}, "demo": {"broken": "none"}}, False),
    ({"config": {"live_url": "https://shop.example"}, "quick_check": {"path": "/cart"}}, False),
    ({"config": {**SHOP, "local_url": 3}, "quick_check": {"path": "/cart"}}, False),
    ({"config": {**SHOP, "local_url": "localhost:5173"}, "quick_check": {"path": "/cart"}}, False),  # not what a run records
    ({"config": {**SHOP, "live_url": "https://me:pw@shop.example"}, "quick_check": {"path": "/cart"}}, False),
    ({"config": SHOP, "quick_check": {"path": "cart"}}, False),
])
def test_use_targets_is_only_offered_when_the_run_recorded_them_exactly(dash: Dash, tmp_path: Path, fields: dict, usable: bool) -> None:  # noqa: F811
    write(tmp_path / "runs", "20260103-100000", verdict="fail", **fields)
    report = json.loads((tmp_path / "runs/20260103-100000/report.json").read_text(encoding="utf-8"))
    assert (recorded_check(report) is not None) == usable
    assert ('href="/?from=20260103-100000"' in dash.get("/history").text + dash.get("/demos").text) == usable
    assert ('href="/?from=20260103-100000"' in dash.get("/runs/20260103-100000/retest").text) == usable
    page = dash.get("/?from=20260103-100000")
    assert page.status_code == (200 if usable else 404)
    if usable:
        assert 'value="http://localhost:5173"' in page.text and 'value="https://shop.example"' in page.text and 'value="/cart"' in page.text
        assert "Nothing has started yet" in page.text and dash.server.jobs.jobs == {}


def test_the_timeout_comes_back_when_the_run_saved_it(tmp_path: Path) -> None:
    write(tmp_path, "20260103-100000", verdict="fail", config=SHOP, quick_check={"path": "/cart"})
    run, flow = tmp_path / "20260103-100000", quick_flow("/cart")
    assert isinstance(flow, Flow) and refill(run) == {"local": SHOP["local_url"], "live": SHOP["live_url"], "path": "/cart", "timeout": "30"}
    save_replay(flow, 12.5, run)
    assert (refill(run) or {})["timeout"] == "12.5"
    (run / "replay.json").write_text("{", encoding="utf-8")
    assert (refill(run) or {})["timeout"] == "30"


@pytest.mark.parametrize("name", ["20260109-100000", "..", "../runs", "C:%5Cx", "http://localhost:5173", ""])
def test_only_a_listed_run_can_be_named(dash: Dash, name: str) -> None:  # noqa: F811
    r = dash.get(f"/?from={name}")
    assert r.status_code == (404 if name else 200) and "Filled in from" not in r.text
