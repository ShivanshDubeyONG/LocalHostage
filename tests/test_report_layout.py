"""Renders real reports in Chromium at desktop and phone width and checks the layout."""
import json
import shutil
from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError, Page, sync_playwright

from localhostage.capture import RequestRecord
from localhostage.check_cmd import run_config
from localhostage.demo import demo_config
from localhostage.demo_apps.harness import running_app
from localhostage.index_html import write_index
from localhostage.report_html import write_html_report
from localhostage.runner import load_run, save_run

SHOT_DIR = Path(__file__).parent.parent / "runs"
WIDTHS = (1280, 400)
LONG = "https://api.example.com/v1/search?q=" + "x" * 300
LONG_BODY = "token=" + "abcdef0123456789" * 40  # no spaces, so it cannot wrap by itself

pytestmark = pytest.mark.browser


def make_run(live_app: str, out: Path) -> Path:
    with running_app("good") as local, running_app(live_app) as live:
        cfg = demo_config(live_app, local.frontend, live.frontend, live.api)
        run_config(cfg, str(out))
    return next(d for d in out.iterdir() if d.is_dir())


def add_long_strings(run_dir: Path) -> None:
    """Make one finding and one request carry a very long URL and body, then re-render."""
    report_path = run_dir / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["findings"][0]["evidence"].append(
        {"kind": "request", "detail": LONG_BODY, "side": "live", "ref": LONG})
    for variant in report["runs"]:
        run = load_run(run_dir / variant["variant"] / "live")
        run.requests.append(RequestRecord("GET", LONG, "fetch", 200, 5.0))
        save_run(run, run_dir / variant["variant"] / "live")
    report_path.write_text(json.dumps(report), encoding="utf-8")
    write_html_report(report, run_dir)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    broken = make_run("wrong_host", tmp_path_factory.mktemp("broken"))
    clean = make_run("good", tmp_path_factory.mktemp("clean"))
    add_long_strings(broken)
    write_index(broken.parent)
    write_index(clean.parent)
    return {"broken": broken, "clean": clean}


@pytest.fixture(scope="module")
def browser(runs):
    # depends on runs: building the runs uses sync playwright itself, which cannot start while this one is open
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


def open_page(browser, width: int, path: Path) -> tuple[Page, list[str]]:
    problems: list[str] = []
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.goto(path.resolve().as_uri())
    page.wait_for_load_state("load")
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    return page, problems


def overflow(page: Page) -> tuple[int, int]:
    return page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("kind", ["broken", "clean"])
@pytest.mark.parametrize("page_name", ["report", "index"])
def test_layout_has_no_overflow_or_console_errors(browser, runs: dict[str, Path], kind: str, width: int, page_name: str, tmp_path: Path) -> None:
    run_dir = runs[kind]
    target = run_dir / "report.html" if page_name == "report" else run_dir.parent / "index.html"
    SHOT_DIR.mkdir(exist_ok=True)
    shot = SHOT_DIR / f"layout-{page_name}-{kind}-{width}.png"
    page, problems = open_page(browser, width, target)
    try:
        scroll_width, inner_width = overflow(page)
        try:
            page.screenshot(path=str(tmp_path / "shot.png"), full_page=True)
        except PlaywrightError as e:
            pytest.fail(f"screenshot failed for {page_name} {kind} at {width}px: {e}")
    finally:
        page.close()
    shutil.copyfile(tmp_path / "shot.png", shot)
    assert problems == [], f"console or page errors for {page_name} {kind} at {width}px: {problems}"
    assert scroll_width <= inner_width, f"{page_name} {kind} overflows at {width}px: {scroll_width} > {inner_width}"
    assert shot.stat().st_size > 0, f"empty screenshot {shot}"


def test_verdict_banner_and_empty_state(runs: dict[str, Path]) -> None:
    broken = (runs["broken"] / "report.html").read_text(encoding="utf-8")
    clean = (runs["clean"] / "report.html").read_text(encoding="utf-8")
    assert 'class="verdict verdict-fail"' in broken and "No problems found" not in broken
    assert 'class="verdict verdict-pass"' in clean and "No problems found" in clean
    assert "<title>LocalHostage report: fail" in broken


def test_long_strings_stay_inside_the_viewport(browser, runs: dict[str, Path]) -> None:
    page, _ = open_page(browser, 400, runs["broken"] / "report.html")
    try:
        wide = page.evaluate(
            "[...document.querySelectorAll('.detail, .ref, td.url')]"
            ".filter(e => e.getBoundingClientRect().right > window.innerWidth).length")
    finally:
        page.close()
    assert wide == 0
