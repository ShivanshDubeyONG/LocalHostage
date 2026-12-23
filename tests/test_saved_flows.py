"""Which saved flows the dashboard offers, and that a Run button starts exactly the one it stands for."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from localhostage.dashboard import server as server_module
from localhostage.dashboard.saved_flows import find_saved_flows, pick_saved_flow
from localhostage.save_flow import run_save_flow
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)

REPO = Path(__file__).resolve().parent.parent


def add_flow(folder: Path, file: str, name: str, live: str = "https://app.example") -> None:
    (folder / f"{name}.flow.yaml").write_text(f"name: {name}\nsteps:\n  - goto: /{name}\n", encoding="utf-8")
    (folder / file).write_text(f"local_url: http://localhost:5173\nlive_url: {live}\nflow: {name}.flow.yaml\n", encoding="utf-8")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The shipped example, unchanged, between a config that sorts before it and one that sorts after it."""
    shutil.copy(REPO / "localhostage.example.yaml", tmp_path)
    (tmp_path / "flows").mkdir()
    shutil.copy(REPO / "flows" / "example.flow.yaml", tmp_path / "flows")
    add_flow(tmp_path, "localhostage.checkout.yaml", "checkout", "https://checkout.example")
    add_flow(tmp_path, "localhostage.search.yaml", "search", "https://search.example")
    return tmp_path


def buttons(page: str) -> dict[str, dict[str, str]]:
    """What each Run button on the page posts, by the name written on its row."""
    found = {}
    for row in re.findall(r'<li class="row">(.*?)</li>', page, re.S):
        name = re.search(r'<h3 class="row-title">(.*?)</h3>', row)
        if name:
            found[name.group(1)] = dict(re.findall(r'type="hidden" name="(index|file)" value="([^"]*)"', row))
    return found


def started_with(dash: Dash, monkeypatch: pytest.MonkeyPatch) -> list[Path]:  # noqa: F811
    """Record which config a click would run, without opening a browser."""
    used: list[Path] = []

    def fake_work(out_dir: str, config_path: Path, timeout_s: float, progress: object):  # noqa: ANN202
        used.append(config_path)
        return lambda: Path(out_dir) / "20260101-100000" / "report.json"

    monkeypatch.setattr(server_module, "saved_flow_work", fake_work)
    return used


def test_the_shipped_example_is_not_a_saved_flow(project: Path) -> None:
    flows = find_saved_flows(project)
    assert [(f.index, f.file, f.name, f.route, f.live_host) for f in flows] == [
        (0, "localhostage.checkout.yaml", "Checkout", "/checkout", "checkout.example"),
        (1, "localhostage.search.yaml", "Search", "/search", "search.example")]
    assert (project / "localhostage.example.yaml").is_file(), "left on disk"


@pytest.mark.parametrize("name, file", [("Checkout", "localhostage.checkout.yaml"), ("Search", "localhostage.search.yaml")])
def test_run_starts_the_config_of_its_own_row_beside_the_example(  # noqa: F811
        dash: Dash, project: Path, monkeypatch: pytest.MonkeyPatch, name: str, file: str) -> None:
    used = started_with(dash, monkeypatch)
    page = dash.get("/").text
    assert "localhostage.example.yaml" not in page and "https://my-app.example.com" not in page
    shown = buttons(page)
    assert list(shown) == ["Checkout", "Search"]
    r = dash.post("/flows/run", {**shown[name], "timeout": "5"})
    assert r.status_code == 303 and r.headers["location"].startswith("/jobs/")
    assert used == [project / file]


def test_a_list_that_changed_since_the_page_opened_starts_nothing(  # noqa: F811
        dash: Dash, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    used = started_with(dash, monkeypatch)
    search = buttons(dash.get("/").text)["Search"]
    add_flow(project, "localhostage.about.yaml", "about")  # sorts first, so every index moves by one
    r = dash.post("/flows/run", {**search, "timeout": "5"})
    assert r.status_code == 400 and "no longer in the list" in r.text and used == []


@pytest.mark.parametrize("form", [
    {"index": "0"}, {"file": "localhostage.search.yaml"}, {"index": "-1", "file": "localhostage.search.yaml"},
    {"index": "0", "file": "localhostage.search.yaml"}, {"index": "1", "file": "../localhostage.search.yaml"},
    {"index": "2", "file": "localhostage.example.yaml"}, {"index": "0", "file": "localhostage.example.yaml"},
    {"index": "0", "file": "C:/Windows/win.ini"}])
def test_only_a_listed_flow_can_be_started(  # noqa: F811
        dash: Dash, project: Path, monkeypatch: pytest.MonkeyPatch, form: dict[str, str]) -> None:
    used = started_with(dash, monkeypatch)
    assert dash.post("/flows/run", {**form, "timeout": "5"}).status_code == 400
    assert used == [] and dash.server.jobs.jobs == {}


def test_a_row_is_a_name_and_a_button_with_the_rest_under_details(dash: Dash, project: Path) -> None:  # noqa: F811
    page = dash.get("/").text
    row = next(r for r in re.findall(r'<li class="row">(.*?)</li>', page, re.S) if ">Search</h3>" in r)
    outside, details = re.sub(r"<details.*?</details>", "", row, flags=re.S), re.search(r"<details.*?</details>", row, re.S)
    assert ">/search · search.example<" in outside and "Run<span" in outside
    assert details and "<details class=\"row-more\">" in details.group(), "closed until it is asked for"
    for detail in ("localhostage.search.yaml", "http://localhost:5173", "https://search.example", "Timeout"):
        assert detail in details.group() and f">{detail}" not in outside, detail


def test_the_timeout_is_still_checked(dash: Dash, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    used = started_with(dash, monkeypatch)
    r = dash.post("/flows/run", {**buttons(dash.get("/").text)["Search"], "timeout": "9999"})
    assert r.status_code == 400 and "between 1 and 300" in r.text and used == []


def test_a_config_whose_flow_is_missing_says_so_and_cannot_be_run(project: Path) -> None:
    (project / "search.flow.yaml").unlink()
    broken = pick_saved_flow(project, "1", "localhostage.search.yaml")
    assert broken is not None and "Cannot read flow file" in broken.error and broken.name == ""


def test_save_flow_refuses_the_name_of_the_shipped_example(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    values = {"name": "example", "local_url": "http://localhost:1", "live_url": "https://a.example", "path": "/", "result": "h1"}
    assert run_save_flow(values, None, str(tmp_path), interactive=False) == 2
    assert "shipped example" in capsys.readouterr().err and list(tmp_path.iterdir()) == []
