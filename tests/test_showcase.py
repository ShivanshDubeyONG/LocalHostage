"""The public showcase: what is written, that every link leads somewhere, and that nothing private or local is in it."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from localhostage.dashboard.run_view import TABS
from showcase.build import DIST, RECORDED, SOURCE, BuildError, Site, page_problems

PAGES = ["index.html", *(f"{slug}/{tab}.html" for slug in ("crash", "fixed") for tab, _ in TABS)]
SHOTS = ["crash/live-failure.png", "crash/live-final.png", "crash/local-final.png", "fixed/live-final.png", "fixed/local-final.png"]


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("showcase") / "dist"
    Site(RECORDED, out).build()
    return out


def read(site: Path, page: str) -> str:
    return (site / page).read_text(encoding="utf-8")


def test_only_the_pages_and_their_screenshots_are_written(site: Path) -> None:
    assert sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()) == sorted(PAGES + SHOTS)


@pytest.mark.parametrize("page", PAGES)
def test_every_link_is_relative_and_leads_to_a_file_and_an_anchor_that_exist(site: Path, page: str) -> None:
    targets = [t for t in re.findall(r'\b(?:href|src)="([^"]*)"', read(site, page)) if not t.startswith("data:") and t != SOURCE]
    assert targets
    for target in targets:
        path, _, anchor = target.partition("#")
        assert not path.startswith("/") and ":" not in path, target
        file = (site / page).parent / path if path else site / page
        assert file.is_file(), f"{page} links to {target}"
        if anchor:
            assert f'id="{anchor}"' in file.read_text(encoding="utf-8"), f"{page} links to {target}"


@pytest.mark.parametrize("page", PAGES)
def test_every_page_says_it_is_recorded_and_has_no_part_that_needs_the_server(site: Path, page: str) -> None:
    html = read(site, page)
    assert "Recorded demo" in html and page_problems(html) == []
    assert "Private evidence" not in html and "summary.json" not in html and "default-src 'none'" in html


def test_the_front_page_has_one_sentence_and_one_primary_action(site: Path) -> None:
    html = read(site, "index.html")
    assert html.count('class="run-face"') == 1
    assert re.search(r'<a class="run-button" href="crash/overview.html"><span class="run-face">Try the demo<', html)
    assert re.findall(r'class="show-says">([^<]*)<', html) == ["Trail search", "HTTP 200, no errors", "HTTP 200, JavaScript error"]


def test_the_two_runs_are_a_live_only_crash_with_200_on_both_sides_and_its_passing_retest(site: Path) -> None:
    crash, retest = read(site, "crash/overview.html"), read(site, "fixed/retest.html")
    assert "Cannot read properties of undefined" in crash and "JavaScript error on live, not on local" in crash
    assert "No failed requests" in read(site, "crash/requests.html")
    assert "No differences found in this flow" in read(site, "fixed/overview.html")
    assert "1 earlier finding is fixed" in retest and 'href="../crash/overview.html"' in retest
    assert 'href="../fixed/retest.html"' in read(site, "crash/retest.html")


@pytest.mark.parametrize("html, said", [
    ("<script>x</script>", "<script"),
    ('<form method="post">', "<form"),
    ("https://my-shop.onrender.com/", "my-shop.onrender.com"),
    (r"C:\Users\someone\app", "C:"),
    ("/home/someone/app", "/home/"),
    ("http://127.0.0.1:8000/", "127.0.0.1"),
    ("replay.json", "replay.json"),
])
def test_a_page_with_something_private_or_local_is_noticed(html: str, said: str) -> None:
    assert said in " ".join(page_problems(html))


def test_a_recording_that_names_another_site_stops_the_build(tmp_path: Path) -> None:
    shutil.copytree(RECORDED, tmp_path / "recorded")
    for file in (tmp_path / "recorded").rglob("*.json"):
        file.write_text(file.read_text(encoding="utf-8").replace("trail-finder.example", "real-app.example.com"), encoding="utf-8")
    with pytest.raises(BuildError, match="names the address real-app.example.com"):
        Site(tmp_path / "recorded", tmp_path / "dist").build()


def test_a_link_without_a_public_page_stops_the_build(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="no public page"):
        Site(RECORDED, tmp_path)._link("/runs/20260101-000000/report.html", "")


def test_missing_recordings_say_how_to_make_them(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="showcase/record.py"):
        Site(tmp_path, tmp_path / "dist")


def test_the_recording_holds_only_what_the_pages_read_and_only_the_two_made_up_sites() -> None:
    files = [p for p in RECORDED.rglob("*") if p.is_file()]
    assert {p.name for p in files} == {"report.json", "retest.json", "run.json", "failure.png", "final.png"}
    for file in (p for p in files if p.suffix == ".json"):
        text = file.read_text(encoding="utf-8")
        assert set(re.findall(r"https?://([^/\"\s]+)", text)) <= {"localhost:5173", "trail-finder.example"}
        assert not re.search(r"[A-Za-z]:\\\\|/home/|/Users/", json.dumps(json.loads(text)))


def test_the_output_folder_is_not_in_git() -> None:
    assert DIST.name == "dist" and "dist/" in (DIST.parents[1] / ".gitignore").read_text(encoding="utf-8").split()
