"""Dashboard pages and the offline report in Chromium, built from real fixture runs (real CLI, real local servers)."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from localhostage import cli
from localhostage.dashboard.server import DashboardServer
from localhostage.runs import list_run_dirs
from localhostage.report_html import write_html_report
from tests.qa import qa_dir
from tests.test_frontend import cited_report
from tests.test_quick_check_browser import PAGE, Site
from tests.test_report_html import make_run_folder

pytestmark = pytest.mark.browser

PAPER = "rgb(220, 224, 197)"  # --paper in base.css
CRASH_PAGE = b"<html><body><h1>ok</h1><script>null.missingField.read()</script></body></html>"
FLOW = 'name: search\nsteps:\n  - goto: /search\n  - click: "#missing"\n  - fill: {selector: "#q", value: rice}\n  - wait_for: "#results"\n'
RUN_TABS = ["overview", "requests", "steps", "retest"]


def serve(site: Site) -> Site:
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


def newest(out: Path) -> str:
    return list_run_dirs(out)[-1].name


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    root = tmp_path_factory.mktemp("pages")
    out = root / "runs"
    base = {"/": (200, PAGE), "/search": (200, PAGE)}
    local = serve(Site(dict(base)))
    live = serve(Site({**base, "/search": (200, CRASH_PAGE)}))
    (root / "flow.yaml").write_text(FLOW, encoding="utf-8")
    (root / "localhostage.yaml").write_text(f"local_url: {local.url}\nlive_url: {live.url}\nflow: flow.yaml\n", encoding="utf-8")
    names: dict[str, str] = {}
    old = os.getcwd()
    os.chdir(root)
    try:
        assert cli.main(["check", "--out", str(out), "--timeout", "3", "--local", local.url, "--live", live.url, "--path", "/search"]) == 1
        names["fail"] = newest(out)
        assert cli.main(["check", "--out", str(out), "--timeout", "3", "--config", "localhostage.yaml"]) == 2
        names["incomplete"] = newest(out)
        assert cli.main(["retest", str(out / names["fail"]), "--out", str(out)]) == 1  # live still crashes
        names["still"] = newest(out)
        live.routes["/search"] = (200, PAGE)  # the fix is deployed
        assert cli.main(["retest", str(out / names["fail"]), "--out", str(out)]) == 0
        names["fixed"] = newest(out)
        assert cli.main(["check", "--out", str(out), "--timeout", "3", "--local", local.url, "--live", live.url, "--path", "/search"]) == 0
        names["pass"] = newest(out)
    finally:
        os.chdir(old)
    dash = DashboardServer(out, root, 0)
    threading.Thread(target=dash.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield {"browser": browser, "base": f"http://127.0.0.1:{dash.server_port}", "out": out, "names": names, "live": live.url, "local": local.url}
        browser.close()
    for s in (local, live, dash):
        s.shutdown()
        s.server_close()


def open_page(env: dict, path: str, width: int = 1280) -> Page:
    page = env["browser"].new_page(viewport={"width": width, "height": 900})
    page.errors = []  # type: ignore[attr-defined]
    page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)  # type: ignore[attr-defined]
    page.goto(f"{env['base']}{path}")
    return page


def run_path(env: dict, case: str, tab: str) -> str:
    return f"/runs/{env['names'][case]}/{tab}"


def overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


# ---- layout: every dashboard page at 390 and 1280 ----

def all_paths(env: dict) -> list[str]:
    paths = ["/", "/history", "/demos"]
    for case in ("fail", "incomplete", "fixed", "pass"):
        paths += [run_path(env, case, tab) for tab in RUN_TABS]
    return paths


@pytest.mark.parametrize("width", [390, 1280])
def test_no_horizontal_overflow_on_any_dashboard_page(env: dict, width: int) -> None:
    for path in all_paths(env):
        page = open_page(env, path, width)
        try:
            assert overflow(page) <= 0, f"{path} overflows at {width}px"
            assert page.errors == [], path
        finally:
            page.close()


def test_every_page_uses_the_paper_theme_and_the_display_face(env: dict) -> None:
    for path in ("/", "/history", "/demos", run_path(env, "fail", "requests"), f"/runs/{env['names']['fail']}/report.html"):
        page = open_page(env, path)
        try:
            bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
            title = "h1" if "/runs/" not in path or path.endswith(".html") else ".brand-name"  # a run is titled by its route, in mono
            faces = page.evaluate(f"['{title}', '.brand-name'].map(s => getComputedStyle(document.querySelector(s))).map(c => [c.fontFamily.split(',')[0], c.fontWeight, c.fontStretch])")
        finally:
            page.close()
        assert bg == PAPER, path
        assert faces == [["Bahnschrift", "700", "75%"]] * 2, path


def test_reduced_motion_rule_is_present_and_switches_animation_off(env: dict) -> None:
    page = env["browser"].new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    try:
        page.goto(f"{env['base']}{run_path(env, 'fail', 'requests')}")
        css = page.evaluate("[...document.styleSheets].flatMap(s => [...s.cssRules]).filter(r => r.media && r.media.mediaText.includes('prefers-reduced-motion')).length")
        name = page.evaluate("getComputedStyle(document.querySelector('.tab-panel')).animationName")
    finally:
        page.close()
    assert css >= 1
    assert name == "none"


# ---- run tabs ----

def test_tabs_are_visible_early_on_a_narrow_screen(env: dict) -> None:
    for case in ("fail", "incomplete"):
        page = open_page(env, run_path(env, case, "overview"), 390)
        try:
            box = page.locator("nav.tabs").bounding_box()
            assert box and box["y"] + box["height"] < 700, f"{case}: tabs start at {box}"
            for link in page.locator("nav.tabs a").all():  # none may be clipped or hidden off to the side
                lb = link.bounding_box()
                assert lb and lb["x"] >= 0 and lb["x"] + lb["width"] <= 390, f"{case}: a tab is outside the screen: {lb}"
            page.screenshot(path=str(qa_dir("pages") / f"{case}-390.png"))
        finally:
            page.close()


def test_tab_links_land_on_the_right_page_and_mark_the_current_one(env: dict) -> None:
    page = open_page(env, run_path(env, "fail", "overview"))
    try:
        labels = page.locator("nav.tabs a").all_inner_texts()
        assert [t.split("\n")[0].strip() for t in labels] == ["Overview", "Requests", "Steps & Console", "Retest"]
        for tab in RUN_TABS:
            page.click(f"nav.tabs a[href$='/{tab}']")
            page.wait_for_url(f"**/{tab}")
            assert page.get_attribute("nav.tabs a[aria-current='page']", "href").endswith(f"/{tab}")
            assert page.locator("nav.tabs a[aria-current='page']").count() == 1
        assert page.errors == []  # type: ignore[attr-defined]
    finally:
        page.close()


def test_keyboard_reaches_the_exports_and_the_tabs_and_every_stop_shows_a_focus_ring(env: dict) -> None:
    page = open_page(env, run_path(env, "fail", "requests"))
    try:
        seen = []
        for _ in range(12):  # skip link, brand, 3 nav links, 2 exports, 4 tabs, the source link in the footer
            page.keyboard.press("Tab")
            seen.append(page.evaluate("""() => { const e = document.activeElement; const c = getComputedStyle(e);
                return [e.textContent.trim().split('\\n')[0].slice(0, 40), c.outlineStyle, parseFloat(c.outlineWidth)]; }"""))
        texts = [re.sub(r" \d+ to look at$", "", s[0]) for s in seen]  # a tab with something to look at says how much
        assert texts.index("Overview") < texts.index("Requests") < texts.index("Steps & Console") < texts.index("Retest")
        assert texts.index("Download shareable summary") < texts.index("Full report") < texts.index("Overview")
        for text, style, width in seen:
            assert style != "none" and width >= 2, f"no visible focus ring on {text!r}"
    finally:
        page.close()


def test_deep_links_from_the_overview_land_on_visible_records(env: dict) -> None:
    page = open_page(env, run_path(env, "fail", "overview"))
    try:
        links = ".result-next a, .compare a"
        count = page.locator(links).count()
        assert count >= 2, "the result and its row must both link to the evidence"
        for i in range(count):
            page.goto(f"{env['base']}{run_path(env, 'fail', 'overview')}")
            page.locator(links).nth(i).click()
            target = page.url.split("#", 1)[1]
            assert page.evaluate("document.querySelector(':target')?.id") == target
            assert page.locator(f"#{target}").is_visible()
            box = page.locator(f"#{target}").bounding_box()
            assert box and 0 <= box["y"] < 900, f"{target} is off the screen: {box}"
    finally:
        page.close()


def test_request_and_step_anchors_resolve_and_failed_things_come_first(env: dict) -> None:
    page = open_page(env, run_path(env, "incomplete", "steps"))
    try:
        failed = page.locator(".failed-steps a")
        assert failed.count() >= 1
        assert page.locator("h2 + .failed-steps, h2 ~ .failed-steps").first.bounding_box()["y"] < page.locator("h3:has-text('Every step')").bounding_box()["y"]
        href = failed.first.get_attribute("href")
        failed.first.click()
        assert page.evaluate("document.querySelector(':target').id") == href[1:]
    finally:
        page.close()
    page = open_page(env, run_path(env, "fail", "requests"))
    try:
        headings = page.locator("h3.group-h").all_inner_texts()
        assert headings[0].lower().startswith("flagged or failed")  # before "Only on one side" and "Matched"
        row = page.get_attribute("table.req-table tbody tr", "id")
        page.goto(f"{env['base']}{run_path(env, 'fail', 'requests')}#{row}")
        assert page.evaluate("document.querySelector(':target').id") == row
    finally:
        page.close()


# ---- retest, history, gallery ----

def test_retest_categories_are_unchanged(env: dict) -> None:
    for case, expected in (("still", "still present"), ("fixed", "fixed")):
        data = json.loads((env["out"] / env["names"][case] / "retest.json").read_text(encoding="utf-8"))
        page = open_page(env, run_path(env, case, "retest"))
        try:
            chips = [re.sub(r"\s*\d+$", "", c.strip().lower()) for c in page.locator(".diff-summary .diff-chip").all_inner_texts()]
            groups = [g.lower() for g, _ in data["diff"].items()]
            assert sorted(chips) == sorted(groups)
            assert expected in chips
            count = page.locator(f".diff-group-{expected.replace(' ', '-')} .diff-list li").count()
            assert count == len(data["diff"][expected]) >= 1
            # still present comes before fixed whenever both exist
            order = [c.lower() for c in page.locator(".diff-group h3").all_inner_texts()]
            assert len(order) == sum(bool(items) for items in data["diff"].values()), "an empty group is only a count"
            assert order == sorted(order, key=lambda t: ["still present", "new", "not verified", "fixed"].index(re.sub(r" \(\d+\)", "", t)))
            assert page.locator("form[action$='/retest'] button.primary").is_visible()
        finally:
            page.close()


def test_history_lists_runs_with_verdict_words_and_the_demo_gallery_keeps_its_actions(env: dict) -> None:
    page = open_page(env, "/history")
    try:
        rows = page.locator(".runs .row")
        verdicts = {r.lower() for r in page.locator(".runs .outcome").all_inner_texts()}
        assert {"fail", "pass", "incomplete"} <= verdicts
        assert rows.count() == len(list_run_dirs(env["out"]))
        row = page.locator(".runs .row", has=page.locator(f"a[href='/runs/{env['names']['fail']}/overview']"))
        assert "/search" in row.inner_text() and "JavaScript error" in row.inner_text()  # what was checked, what happened
        box = row.bounding_box()
        row.hover()
        page.wait_for_timeout(250)
        assert row.bounding_box() == box, "hovering a row must not move it"
        page.mouse.click(box["x"] + box["width"] - 6, box["y"] + 6)  # the far corner, nowhere near the link text
        page.wait_for_url("**/overview")
    finally:
        page.close()
    page = open_page(env, "/demos")
    try:
        buttons = page.locator(".demo-list button").all_inner_texts()
        assert buttons and all(b.startswith("Run demo") for b in buttons)
        assert page.locator(".demo-list button").first.bounding_box()["height"] >= 40
    finally:
        page.close()


# ---- exports: shareable summary is safe, full report is private ----

def test_shareable_summary_is_easy_to_find_and_leaves_out_private_data(env: dict) -> None:
    page = open_page(env, run_path(env, "fail", "overview"), 390)
    try:
        link = page.locator("a.action-share")
        assert link.is_visible()
        with page.expect_download() as info:
            link.click()
        text = Path(info.value.path()).read_text(encoding="utf-8")
        rows = page.locator(".run-exports li").all_inner_texts()
        assert ["No URLs or page text" in r for r in rows] == [True, False] and ["Private evidence" in r for r in rows] == [False, True]
    finally:
        page.close()
    body = json.loads(text)
    assert body["verdict"] == "fail"
    for secret in (env["live"], env["local"], "/search", "missingField", "127.0.0.1"):
        assert secret not in text, secret


def test_qa_screenshots_are_written_outside_git(env: dict) -> None:
    folder = qa_dir("pages")
    shots = {"history-1280": ("/history", 1280), "demos-390": ("/demos", 390), "retest-1280": (run_path(env, "still", "retest"), 1280),
             "steps-1280": (run_path(env, "incomplete", "steps"), 1280), "overview-1280": (run_path(env, "fail", "overview"), 1280)}
    for name, (path, width) in shots.items():
        page = open_page(env, path, width)
        try:
            page.screenshot(path=str(folder / f"{name}.png"))
        finally:
            page.close()
    assert (folder / "overview-1280.png").is_file()


# ---- standalone report, offline ----

def test_standalone_report_renders_offline_without_scripts_and_exposes_evidence(env: dict) -> None:
    report = env["out"] / env["names"]["fail"] / "report.html"
    html = report.read_text(encoding="utf-8")
    assert "<script" not in html.lower()
    assert not re.search(r"""<(?!a )[^>]*(src|href)=["']https?://""", html)  # the footer link is only followed on a click
    ctx = env["browser"].new_context(viewport={"width": 1280, "height": 900}, offline=True)
    page = ctx.new_page()
    failed: list[str] = []
    page.on("requestfailed", lambda r: failed.append(r.url))
    page.on("pageerror", lambda e: failed.append(str(e)))
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    try:
        page.goto(report.resolve().as_uri())
        assert page.inner_text("h1").strip()
        assert page.inner_text(".verdict").lower().startswith("verdict: fail")
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == PAPER
        assert page.evaluate("getComputedStyle(document.querySelector('h1')).fontWeight") == "700"
        finding = page.locator("article.finding").first
        assert finding.is_visible()
        assert finding.locator("details.evidence").count() == 1
        finding.locator("details.evidence > summary").click()
        assert finding.locator("details.evidence li").first.is_visible()  # the evidence is reachable, not just in the HTML
        assert page.locator("table.requests").count() >= 1
        assert overflow(page) <= 0
        page.set_viewport_size({"width": 390, "height": 800})
        assert overflow(page) <= 0
        page.screenshot(path=str(qa_dir("pages") / "report-390.png"), full_page=False)
    finally:
        ctx.close()
    assert [u for u in requested if not u.startswith("file:")] == []
    assert failed == []


@pytest.mark.parametrize("width", [1440, 1280, 1000, 390])
def test_the_flag_of_a_request_stays_readable_beside_two_long_urls(env: dict, tmp_path: Path, width: int) -> None:
    run = make_run_folder(tmp_path / "20260101-100000")
    page = open_page(env, "/demos", width)
    try:
        page.goto(write_html_report(cited_report(), run).resolve().as_uri())
        flag = page.locator(".flag-text").first.bounding_box()
        assert flag["width"] > flag["height"], "one line, not one letter per line"
        assert overflow(page) <= 0
    finally:
        page.close()
