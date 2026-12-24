"""The public showcase: what is written, that every link leads somewhere, and that nothing private or local is in it."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from localhostage.dashboard.run_view import TABS
from localhostage.desktop import data_dir
from localhostage.save_flow import fill_missing, to_answers
from showcase.build import DIST, DOWNLOAD, INSTALLER, RECORDED, SOURCE, STORE, BuildError, Installer, Site, page_problems

PAGES = ["index.html", "save-a-flow.html", "privacy.html", *(f"{slug}/{tab}.html" for slug in ("crash", "fixed") for tab, _ in TABS)]
SHOTS = ["crash/live-failure.png", "crash/live-final.png", "crash/local-final.png", "fixed/live-final.png", "fixed/local-final.png",
         "first-check/enter.jpg", "first-check/open.jpg", "first-check/read.jpg"]
LISTING = "https://apps.microsoft.com/detail/9NEXAMPLE000"
SETUP = Installer("9.8.7", "123 MB", "ab" * 32, unsigned_preview=True)
OUTSIDE = {SOURCE, DOWNLOAD.url, INSTALLER.url if INSTALLER else SOURCE}


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """As it is published, with whatever build.py names as the download."""
    out = tmp_path_factory.mktemp("showcase") / "dist"
    Site(RECORDED, out).build()
    return out


@pytest.fixture(scope="module")
def zip_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("zip") / "dist"
    Site(RECORDED, out, "", None).build()
    return out


def test_an_installer_is_either_signed_by_somebody_or_an_unsigned_preview() -> None:
    signed = Installer("1.0.0", "1 MB", "0" * 64, publisher="Example Publisher")
    assert (SETUP.trust, signed.trust) == ("Unsigned preview", "Signed by Example Publisher")
    assert SETUP.file.endswith("-setup-unsigned.exe") and signed.file.endswith("-setup.exe")
    for wrong in ({}, {"publisher": "Example Publisher", "unsigned_preview": True}):
        with pytest.raises(BuildError, match="publisher or unsigned_preview"):
            Installer("1.0.0", "1 MB", "0" * 64, **wrong)


def read(site: Path, page: str) -> str:
    return (site / page).read_text(encoding="utf-8")


def test_only_the_pages_and_their_screenshots_are_written(site: Path) -> None:
    assert sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()) == sorted(PAGES + SHOTS)


@pytest.mark.parametrize("page", PAGES)
def test_every_link_is_relative_and_leads_to_a_file_and_an_anchor_that_exist(site: Path, page: str) -> None:
    targets = [t for t in re.findall(r'\b(?:href|src)="([^"]*)"', read(site, page)) if not t.startswith("data:") and t not in OUTSIDE]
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
    assert ("Recorded demo" in html or page in ("save-a-flow.html", "privacy.html")) and page_problems(html) == []
    assert "Private evidence" not in html and "summary.json" not in html and "default-src 'none'" in html


def test_without_an_installer_the_front_page_leads_with_the_zip_and_then_the_demo(zip_site: Path) -> None:
    html = read(zip_site, "index.html")
    actions = html.split('class="show-actions">')[1].split("</div>")[0]
    assert re.findall(r'class="([^"]+)" href="([^"]+)">([^<]+?) ?<', actions) == [
        ("show-button show-main", DOWNLOAD.url, "Download for Windows"), ("show-button", "crash/overview.html", "Try the demo")]
    assert f"Portable Windows preview · {DOWNLOAD.version}<" in actions and f"ZIP, {DOWNLOAD.size}. Opens in your browser." in actions
    assert html.index("show-actions") < html.index('id="demo"') < html.index('id="use"')
    assert DOWNLOAD.sha256 in html.split('id="use"')[1]


def test_the_demo_shows_both_recorded_sides_and_the_way_to_the_retest(site: Path) -> None:
    demo = read(site, "index.html").split('id="demo"')[1].split("</section>")[0]
    assert "Recorded demo" in demo and re.findall(r"HTTP (\d+)</span>", demo) == ["200", "200"]
    assert re.findall(r'class="show-address">([^<]+)<', demo) == ["localhost:5173/trails", "trail-finder.example/trails"]
    assert re.findall(r'<img src="([^"]+)"', demo) == ["crash/local-final.png", "crash/live-failure.png"]
    assert re.findall(r'href="([^"]+)"><span class="outcome verdict-(\w+)', demo) == [("crash/overview.html", "fail"), ("fixed/retest.html", "pass")]


def test_the_front_page_leaves_times_and_exception_text_to_the_reports(site: Path) -> None:
    html = read(site, "index.html").split("</style>")[1]
    assert "Cannot read" not in html and not re.search(r"\b\d{1,2}:\d{2}\b|\b20\d\d\b", html)


def test_the_download_is_one_versioned_file_with_its_checksum() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", DOWNLOAD.version) and re.fullmatch(r"[0-9a-f]{64}", DOWNLOAD.sha256) and re.fullmatch(r"\d+ MB", DOWNLOAD.size)
    assert DOWNLOAD.url == f"{SOURCE}/releases/download/v{DOWNLOAD.version}/LocalHostage-{DOWNLOAD.version}-windows-x64.zip"


def test_the_published_pages_offer_what_build_names_and_no_store_before_there_is_a_listing(site: Path) -> None:
    assert STORE == ""
    pages = "".join(read(site, page) for page in PAGES)
    assert "apps.microsoft.com" not in pages and ".msix" not in pages and DOWNLOAD.url in pages
    assert set(re.findall(r"[^/\"]+\.exe(?=\")", pages)) == ({INSTALLER.file} if INSTALLER else set())


@pytest.mark.parametrize("signed", [False, True], ids=["unsigned", "signed"])
def test_with_an_installer_the_button_is_the_file_and_says_whether_it_is_signed(tmp_path: Path, signed: bool) -> None:
    setup = Installer("9.8.7", "123 MB", "ab" * 32, publisher="Example Publisher") if signed else SETUP
    Site(RECORDED, tmp_path / "dist", "", setup).build()
    home, guide = read(tmp_path / "dist", "index.html"), read(tmp_path / "dist", "save-a-flow.html")
    actions = home.split('class="show-actions">')[1].split("</div>")[0]
    assert f'href="{setup.url}">Download Windows installer' in actions and "123 MB" in actions and "Try the demo" in actions
    assert f"9.8.7 · Windows x64 · {'Signed by Example Publisher' if signed else 'Unsigned preview'} · 123 MB" in re.sub(r"<[^>]+>", "", actions)
    assert "Run setup, then open LocalHostage from Start" in actions
    use = home.split('id="use"')[1]
    assert ("Run anyway" in use, "Keep anyway" in use, "Unsigned" in home, "not code-signed, so" in use) == (not signed,) * 4
    assert f'{DOWNLOAD.url}">Portable Windows preview · {DOWNLOAD.version}</a>' in use and "opens the dashboard in your browser" in use
    assert setup.sha256 in use and DOWNLOAD.sha256 in use and "privacy.html" in use
    assert "It is in the Start menu" in guide and "With the portable ZIP" in guide


def test_with_a_store_listing_the_button_leads_there_and_the_zip_is_the_second_choice(tmp_path: Path) -> None:
    store = LISTING
    Site(RECORDED, tmp_path / "dist", store, SETUP).build()
    home, guide = read(tmp_path / "dist", "index.html"), read(tmp_path / "dist", "save-a-flow.html")
    actions = home.split('class="show-actions">')[1].split("</div>")[0]
    assert f'href="{store}">Get it from Microsoft Store' in actions and DOWNLOAD.url not in actions and SETUP.file not in home
    use = home.split('id="use"')[1]
    assert "Start menu" in use and "Run anyway" not in use and "xtract all" not in use.split("</ol>")[0]
    assert "Try the demo" in actions and "privacy.html" in use
    assert f'{DOWNLOAD.url}">Portable Windows preview · {DOWNLOAD.version}</a>' in use.split("<details>")[0] and "opens the dashboard in your browser" in use
    assert DOWNLOAD.sha256 in use.split("<details>")[1]
    assert "under Saved flows" in guide and "Start menu" not in guide and "With the portable ZIP" in guide


def test_the_first_check_is_three_steps_with_a_real_screenshot_each(zip_site: Path) -> None:
    use = read(zip_site, "index.html").split('id="use"')[1].split("</section>")[0]
    assert re.findall(r"<h3>([^<]+)</h3>", use) == ["Open LocalHostage", "Enter the two URLs", "Read the result"]
    assert re.findall(r'<img src="([^"]+)"', use) == ["first-check/open.jpg", "first-check/enter.jpg", "first-check/read.jpg"]
    assert "extract all of it" in use and "opens the dashboard in your browser" in use and "Example data" in use
    assert "This check opens one route" in use and 'href="save-a-flow.html"' in use


def test_the_privacy_page_says_where_the_data_is_and_is_linked_beside_the_download(site: Path) -> None:
    assert 'href="privacy.html">Privacy' in read(site, "index.html").split('id="use"')[1]
    page = read(site, "privacy.html")
    assert str(data_dir().relative_to(Path.home())) == "LocalHostage" and r"%USERPROFILE%\LocalHostage" in page
    assert "None of it is sent to me" in page and "delete the LocalHostage folder" in page


def test_the_guide_answers_the_questions_that_save_a_flow_really_asks(site: Path) -> None:
    html = read(site, "save-a-flow.html")
    shown = [(ask, answer) for ask, answer in re.findall(r"<dt>([^<]+)</dt><dd>([^<]+)</dd>", html)]
    asked: list[str] = []

    def reply(question: str) -> str:
        asked.append(question)
        return shown[len(asked) - 1][1]

    answers = to_answers(fill_missing({}, True, reply))
    assert len(asked) == len(shown) and all(q.startswith(ask) for q, (ask, _) in zip(asked, shown)), list(zip(asked, shown))
    assert answers.submit == "click" and answers.expect == "Pine Ridge"
    assert re.findall(r"<figcaption><strong>([^<]+)", html)[1:4] == ["Open the page", "Interact", "Check the result"]
    assert 'href="index.html#use">Back to setup' in html and "Use a saved flow when the bug only appears after you type, click, or wait for a result." in html


def test_the_public_styles_stay_out_of_the_recorded_runs(site: Path) -> None:
    """The run pages are the dashboard's own. They carry the sheet, but none of its show- parts."""
    for page in PAGES[3:]:
        assert not re.search(r'class="[^"]*(?<!page-)\bshow-', read(site, page).split("</style>")[1]), page


def test_only_the_failing_overview_leads_straight_to_the_passing_retest(site: Path) -> None:
    link = 'href="../fixed/retest.html">See the passing retest<'
    assert [page for page in PAGES if link in read(site, page)] == ["crash/overview.html"]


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


def test_a_recording_that_tells_another_story_stops_the_build(tmp_path: Path) -> None:
    shutil.copytree(RECORDED, tmp_path / "recorded")
    first, second = sorted((tmp_path / "recorded").iterdir())
    second.rename(tmp_path / "recorded" / "0")  # now the passing run comes first
    with pytest.raises(BuildError, match="front page does not describe"):
        Site(tmp_path / "recorded", tmp_path / "dist")._check_story()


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
