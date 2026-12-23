"""Lists are put together by project: one row each on New check, one section each in History."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from localhostage.dashboard.pages import short_days, split_runs
from localhostage.dashboard.projects import Project, by_project
from localhostage.site_name import site_name
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_dashboard_history import HIGH, write

SHOP, API, BLOG = ({"live_url": f"https://{h}"} for h in ("shop-x1y2.onrender.com", "shop-z9q8.onrender.com", "blog.vercel.app"))


@pytest.mark.parametrize("site, name", [
    ("staygrid-z1xq.onrender.com", "Staygrid"),
    ("indexora.onrender.com", "Indexora"),
    ("My-Shop.vercel.app", "My shop"),
    ("shop-0f3a9c1b2d4e.herokuapp.com", "Shop"),
    ("team-blog.onrender.com", "Team blog"),  # four letters without a digit are a word
    ("app-2024.onrender.com", "App 2024"),
    ("a1b2.onrender.com", "A1b2"),
    ("www.shop.example", "shop.example"),
    ("staging.shop.example", "staging.shop.example"),
    ("onrender.com", "onrender.com"),
    ("127.0.0.1:58009", "127.0.0.1:58009"),
    ("", "No live address"),
])
def test_a_project_is_named_after_its_address(site: str, name: str) -> None:
    assert site_name(site) == name


def projects(out: Path) -> list[Project]:
    return by_project(short_days(split_runs(out)[0], date(2026, 1, 9)))


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    out = tmp_path / "runs"
    write(out, "20260101-100000", verdict="fail", findings=[HIGH], config=SHOP, quick_check={"path": "/"})
    write(out, "20260102-100000", verdict="fail", findings=[HIGH], config=SHOP, quick_check={"path": "/cart"})
    write(out, "20260103-100000", verdict="pass", config=BLOG, quick_check={"path": "/"})
    write(out, "20260104-100000", verdict="pass", config=SHOP, quick_check={"path": "/"})
    return out


def test_a_project_counts_the_newest_run_of_each_check(runs: Path) -> None:
    shop, blog = projects(runs)
    assert (shop.name, shop.sites, len(shop.runs)) == ("Shop", ["shop-x1y2.onrender.com"], 3)
    assert [r["name"] for r in shop.checks] == ["20260104-100000", "20260102-100000"], "the first run of / was replaced by a newer one"
    assert shop.lead["title"] == "Cart" and shop.detail == "Cart · 1 of 2 checks did not pass"
    assert blog.row["title"] == "Blog" and blog.row["context"] == "Front page · blog.vercel.app"


def test_a_project_passes_only_when_every_check_does(runs: Path) -> None:
    write(runs, "20260105-100000", verdict="blocked", status="blocked", config=SHOP, quick_check={"path": "/cart"})
    assert projects(runs)[0].lead["verdict"] == "blocked"
    write(runs, "20260106-100000", verdict="pass", config=SHOP, quick_check={"path": "/cart"})
    shop = projects(runs)[0]
    assert shop.lead["verdict"] == "pass" and shop.detail == "2 checks"


def test_routes_that_only_differ_in_their_query_are_two_checks(tmp_path: Path) -> None:
    for i, guests in enumerate((1, 2)):  # the list cuts the query, so both rows read the same
        write(tmp_path, f"2026010{i + 1}-100000", verdict="pass", config=SHOP, quick_check={"path": f"/hotels?in=Goa&guests={guests}"})
    assert len(projects(tmp_path)[0].checks) == 2


def test_a_frontend_and_its_api_are_one_project_and_every_row_says_which(runs: Path) -> None:
    write(runs, "20260105-100000", verdict="pass", config=API, quick_check={"path": "/"})
    shop = projects(runs)[0]
    assert shop.sites == ["shop-z9q8.onrender.com", "shop-x1y2.onrender.com"]
    assert [r["context"] for r in shop.checks] == [
        "Quick Check · shop-z9q8.onrender.com", "Quick Check · shop-x1y2.onrender.com", "Quick Check · /cart · shop-x1y2.onrender.com"]


def test_new_check_has_one_row_per_project_and_history_one_section(dash: Dash, runs: Path) -> None:  # noqa: F811
    home, history = dash.get("/").text, dash.get("/history").text
    assert home.count('class="row row-unfolds"') == 1 and ">Blog</a>" in home and ">All 4 runs</a>" in home
    assert 'href="/history#project-shop">All 3 runs of Shop</a>' in home and 'id="project-shop"' in history
    assert '"/runs/20260101-100000/overview"' not in home and '"/runs/20260101-100000/overview"' in history
    shop, blog = history.index('id="project-shop-name">Shop</h2>'), history.index('id="project-blog-name">Blog</h2>')
    assert shop < history.index("/runs/20260101-100000/overview") < blog
    assert '<span class="run-project">Shop</span>' in dash.get("/runs/20260104-100000/overview").text


def test_only_the_last_five_projects_are_on_new_check(dash: Dash, tmp_path: Path) -> None:  # noqa: F811
    for i in range(1, 8):
        write(tmp_path / "runs", f"2026010{i}-100000", verdict="pass", config={"live_url": f"https://site{i}.example"}, quick_check={"path": "/"})
    home = dash.get("/").text
    assert [f">site{i}.example</a>" in home for i in range(1, 8)] == [False, False] + [True] * 5
