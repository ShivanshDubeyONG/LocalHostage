"""The report and runs index as pages: request trace, palette contrast, keyboard, motion, layout.

Browser tests here use a synthetic run folder (no demo servers), so they stay fast.
"""
import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from localhostage.capture import RequestRecord
from localhostage.dashboard.pages import render as render_page
from localhostage.index_html import build_rows, render_index, write_index
from localhostage.report_html import render_report, write_html_report
from localhostage.report_view import cited_by, headline, nice_time, row_state, trace
from tests.test_report_html import EVIL, make_report, make_run_folder

STATIC = Path(__file__).parent.parent / "src" / "localhostage" / "static"
LIVE_URL = f"http://live.test/api?q={EVIL}"  # the live request make_run_folder records (status 500)


def req(url: str, status: int | None = 200, failure: str = "") -> RequestRecord:
    return RequestRecord("GET", url, "fetch", status, 5.0, failure)


def cited_report() -> dict:
    report = make_report()
    report["findings"][0]["evidence"][0]["ref"] = LIVE_URL
    return report


# --- view helpers -----------------------------------------------------------------

def test_row_states() -> None:
    refs = {"http://b/x": ["wrong_api_host"]}
    assert row_state({"local": req("http://a/x"), "live": req("http://b/x")}, refs) == ("cited", ["wrong_api_host"])
    assert row_state({"local": req("http://a/y"), "live": req("http://b/y", 500)}, refs) == ("differs", [])
    assert row_state({"local": req("http://a/y"), "live": req("http://b/y", None, "net::ERR_FAILED")}, refs) == ("differs", [])
    assert row_state({"local": req("http://a/z"), "live": None}, refs) == ("one-side", [])
    assert row_state({"local": req("http://a/w", 404), "live": req("http://b/w", 404)}, refs) == ("same", [])


def test_trace_counts_and_positions() -> None:
    rows = [{"local": req("a"), "live": req("b"), "state": "same", "cited": []},
            {"local": req("c"), "live": req("d"), "state": "cited", "cited": ["x"]},
            {"local": req("e"), "live": None, "state": "one-side", "cited": []}]
    t = trace(rows)
    assert (t["total"], t["flagged"], t["ids"]) == (3, 1, ["x"]) and t["one_side"] == 1
    assert [m["pos"] for m in t["marks"]] == [16.67, 50.0, 83.33]
    assert [m["step"] for m in t["marks"]] == [0.0, 0.5, 1.0]
    assert t["marks"][2]["live"] is False and trace([])["total"] == 0


def test_cited_by_collects_check_ids_per_ref() -> None:
    findings = [{"check_id": "a", "evidence": [{"ref": "u"}, {"ref": ""}]}, {"check_id": "b", "evidence": [{"ref": "u"}]}]
    assert cited_by(findings) == {"u": ["a", "b"]}


def test_headline_and_time() -> None:
    assert headline([{"severity": "medium"}]) == "Live behaves differently from local."
    assert headline([{"severity": "low"}]) == "No serious differences between local and live."
    assert headline([]) == "No findings on this flow."
    assert headline([], scope={"kind": "quick", "routes": ["/"]}) == "No findings on /"
    assert headline([{"severity": "info"}], scope={"kind": "quick", "routes": ["/"]}) == "No serious differences between local and live."
    assert headline([], "incomplete") == "Comparison incomplete: part of the flow was not compared."
    assert nice_time("2026-12-20T16:31:05") == "20 Dec 2026, 16:31:05"
    assert nice_time("garbage") == "garbage"


def test_cited_request_is_flagged_in_trace_and_table(tmp_path: Path) -> None:
    html = render_report(cited_report(), make_run_folder(tmp_path))
    assert 'class="req req-cited"' in html
    assert "1 flagged" in html and "http_error_status</span>" in html
    assert html.count("tick tick-cited") == 2  # one mark on each lane


def test_index_rows_name_the_live_site_or_demo(tmp_path: Path) -> None:
    for name, extra in (("20260101-100000", {"config": {"live_url": "https://app.example.com"}}),
                        ("20260102-100000", {"config": {}, "demo": {"broken": "none"}})):
        (tmp_path / name).mkdir()
        report = {"created": "2026-01-01T10:00:00", "verdict": "pass", "findings": []} | extra
        (tmp_path / name / "report.json").write_text(json.dumps(report), encoding="utf-8")
    rows = {r["name"]: r for r in build_rows(tmp_path)}
    assert rows["20260101-100000"]["live"] == "https://app.example.com"
    assert rows["20260102-100000"]["demo"] == "none"
    html = render_index(tmp_path)
    assert "https://app.example.com" in html and "Demo, no broken app" in html


def test_pages_are_self_contained(tmp_path: Path) -> None:
    make_run_folder(tmp_path / "20260101-100000")
    report = write_html_report(cited_report(), tmp_path / "20260101-100000").read_text(encoding="utf-8")
    (tmp_path / "20260101-100000" / "report.json").write_text(json.dumps(cited_report()), encoding="utf-8")
    index = render_index(tmp_path)
    for html in (report, index):
        assert "<script" not in html
        assert not re.search(r'<(?!a )[^>]*(?:src|href)="(?:https?:)?//', html), "a page must not load anything from the network"
        assert re.findall(r'<a [^>]*href="(https?://[^"]+)"', html) == ["https://github.com/ShivanshDubeyONG/LocalHostage"]
        assert "Made by Shivansh Dubey" in html


def test_report_and_index_carry_the_same_mark_as_the_dashboard(tmp_path: Path) -> None:
    make_run_folder(tmp_path / "20260101-100000")
    report = render_report(cited_report(), tmp_path / "20260101-100000")
    mark = re.search(r'<svg class="mark".*?</svg>', render_page("home", latest=None, recent=[], saved=[], flows_dir=Path("shop"), values={}, wrong={}, token="t"), re.S)
    assert mark and "mark-eyes" in mark.group(0)
    for html in (report, render_index(tmp_path)):
        assert mark.group(0) in html
        assert 'rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in html


# --- palette ----------------------------------------------------------------------

def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-f]{6})", block))


def _luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_palette_meets_wcag_aa() -> None:
    """One light paper theme (design-reference.md); the dark theme was dropped in P10-T3."""
    css = (STATIC / "base.css").read_text(encoding="utf-8")
    assert "prefers-color-scheme" not in css
    t = _tokens(css.split(":root {")[1])
    text_pairs = [("ink", "paper"), ("ink-2", "paper"), ("ink-3", "paper"), ("ink-3", "paper-2"), ("ink-2", "paper-2"),
                  ("action", "paper"), ("action", "paper-2"), ("verified", "paper"), ("verified", "paper-2"), ("signal", "paper"), ("signal", "paper-2"),
                  ("on-signal", "signal-fill"), ("hold", "paper"), ("signal", "signal-tint"), ("verified", "verified-fill"),
                  *((fg, "paper-low") for fg in ("ink", "ink-2", "ink-3", "action", "verified", "signal", "hold")),
                  ("hold", "hold-fill")]
    for fg, bg in text_pairs:
        assert contrast(t[fg], t[bg]) >= 4.5, f"--{fg} on --{bg} is {contrast(t[fg], t[bg]):.2f}"
    assert contrast(t["signal-fill"], t["paper"]) >= 3, "flag marks must stand out from the page"
    for mark in ("mark-pass", "mark-fail", "mark-hold"):
        assert contrast(t[mark], t["paper-low"]) >= 3, f"--{mark} must be visible beside its word"
    assert contrast(t["rule-strong"], t["paper-low"]) >= 3, "input borders must be visible"


# --- in the browser ---------------------------------------------------------------

@pytest.fixture(scope="module")
def pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("runs")
    run = make_run_folder(out / "20260101-100000")
    report = cited_report()
    (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
    write_html_report(report, run)
    write_index(out)
    return {"report": run / "report.html", "index": out / "index.html"}


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.mark.browser
@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width,scale", [(320, 2), (360, 2), (390, 2), (1100, 1), (1440, 1)])
@pytest.mark.parametrize("name", ["report", "index"])
def test_no_horizontal_overflow(browser, pages: dict[str, Path], name: str, width: int, scale: int, scheme: str) -> None:
    page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=scale, color_scheme=scheme)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    try:
        page.goto(pages[name].resolve().as_uri())
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        scroll, inner = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    finally:
        page.close()
    assert scroll <= inner, f"{name} overflows at {width}px ({scheme}): {scroll} > {inner}"
    assert errors == []


@pytest.mark.browser
@pytest.mark.parametrize("name", ["report", "index"])
def test_landmarks_and_heading_order(browser, pages: dict[str, Path], name: str) -> None:
    page = browser.new_page()
    try:
        page.goto(pages[name].resolve().as_uri())
        levels = page.eval_on_selector_all("h1, h2, h3, h4", "els => els.map(e => Number(e.tagName[1]))")
        landmarks = page.evaluate("['header.masthead', 'main', 'footer'].map(s => document.querySelectorAll(s).length)")
        lang = page.evaluate("document.documentElement.lang")
    finally:
        page.close()
    assert levels[0] == 1 and levels.count(1) == 1
    assert all(b - a <= 1 for a, b in zip(levels, levels[1:])), f"heading levels skip: {levels}"
    assert landmarks == [1, 1, 1] and lang == "en"


@pytest.mark.browser
def test_keyboard_reaches_evidence_and_disclosure_does_not_move(browser, pages: dict[str, Path]) -> None:
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    try:
        page.goto(pages["report"].resolve().as_uri())
        page.keyboard.press("Tab")
        first = page.evaluate("[document.activeElement.textContent, getComputedStyle(document.activeElement).outlineStyle]")
        for _ in range(12):
            if page.evaluate("document.activeElement.textContent.startsWith('Evidence')"):
                break
            page.keyboard.press("Tab")
        summary = page.locator("details.evidence > summary")
        before = summary.bounding_box()
        scroll_before = page.evaluate("window.scrollY")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        opened = page.evaluate("document.querySelector('details.evidence').open")
        after = summary.bounding_box()
        scroll_after = page.evaluate("window.scrollY")
        focused = page.evaluate("document.activeElement.tagName")
        height = before["height"]
    finally:
        page.close()
    assert first == ["Skip to findings", "solid"], "the skip link is first and shows a focus ring"
    assert opened and focused == "SUMMARY"
    assert (after["x"], after["y"]) == (before["x"], before["y"]) and scroll_after == scroll_before
    assert height >= 44, "the disclosure row is a full-size target"


@pytest.mark.browser
def test_motion_is_finite_and_reduced_motion_shows_the_final_frame(browser, pages: dict[str, Path]) -> None:
    page = browser.new_page()
    try:
        page.goto(pages["report"].resolve().as_uri())
        timings = page.evaluate("document.getAnimations().map(a => a.effect.getComputedTiming())")
        page.evaluate("document.getAnimations().forEach(a => a.finish())")
        animated_end = page.evaluate("getComputedStyle(document.querySelector('.lane-live .tick-cited')).transform")
    finally:
        page.close()
    calm = browser.new_page(reduced_motion="reduce")
    try:
        calm.goto(pages["report"].resolve().as_uri())
        running = calm.evaluate("document.getAnimations().length")
        calm_end = calm.evaluate("getComputedStyle(document.querySelector('.lane-live .tick-cited')).transform")
    finally:
        calm.close()
    assert timings, "the trace animates on a normal load"
    assert all(t["iterations"] == 1 for t in timings), "nothing loops"
    assert max(t["endTime"] for t in timings) <= 3500, "the first-load sequence ends within 3.5 s"
    assert running == 0
    assert calm_end == animated_end, "reduced motion shows the same final frame, at once"


@pytest.mark.browser
def test_index_rows_open_their_report_from_anywhere_on_the_row(browser, pages: dict[str, Path]) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 800})
    try:
        page.goto(pages["index"].resolve().as_uri())
        page.evaluate("document.getAnimations().forEach(a => a.finish())")
        row = page.locator("tr.run")
        row.scroll_into_view_if_needed()
        box = row.bounding_box()
        with page.expect_navigation():
            page.mouse.click(box["x"] + 10, box["y"] + 10)  # the date cell, far from the link text
        url = page.url
    finally:
        page.close()
    assert url.endswith("/20260101-100000/report.html")
