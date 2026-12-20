from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright

from localhostage import cli
from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.report_html import render_report, write_html_report
from localhostage.runner import Run, StepResult, save_run
from localhostage.demo_apps.harness import running_app
from tests.test_cli_check import write_config

EVIL = "<script>alert('x')</script>"
SCREENSHOT_DIR = Path(__file__).parent.parent / "runs"


def summary(url: str) -> dict:
    return {"url": url, "ok": True, "steps": 1, "failed_step": "", "requests": 1,
            "console_messages": 0, "page_errors": 0, "captures": {"answer": EVIL}}


def make_report() -> dict:
    return {
        "created": "2026-01-01T10:00:00",
        "verdict": "fail",
        "config": {"local_url": "http://localhost:5173", "live_url": "https://live.example.com", "flow": "f.yaml"},
        "findings": [{
            "check_id": "http_error_status", "title": f"Live API fails {EVIL}", "severity": "high",
            "confidence": "high", "summary": f"summary {EVIL}", "suggested_fix": f"fix {EVIL}",
            "evidence": [{"kind": "console", "detail": f"console says {EVIL}", "side": "live", "ref": f"https://x/{EVIL}"}],
        }],
        "runs": [{"variant": "a", "local": summary("http://localhost:5173"), "live": summary("https://live.example.com")}],
    }


def make_run_folder(base: Path, with_runs: bool = True) -> Path:
    if with_runs:
        for side, status in (("local", 200), ("live", 500)):
            d = base / "a" / side
            d.mkdir(parents=True)
            (d / "final.png").write_bytes(b"not really a png")
            run = Run(url=f"http://{side}.test", variant="a", steps=[StepResult(0, "goto", {}, True)],
                      screenshots={"final": "final.png"}, page_errors=[f"boom {EVIL}"],
                      console=[ConsoleRecord("error", f"bad {EVIL}"), ConsoleRecord("log", "fine")])
            run.requests = [RequestRecord("GET", f"http://{side}.test/api?q={EVIL}", "fetch", status, 12.4)]
            save_run(run, d)
    return base


def test_report_has_key_content(tmp_path: Path) -> None:
    html = render_report(make_report(), make_run_folder(tmp_path))
    assert "Verdict: fail" in html
    assert "http://localhost:5173" in html and "https://live.example.com" in html
    assert "http_error_status" in html and "sev-high" in html
    assert "<details" in html and "Evidence (1)" in html
    assert "Variant: a" in html and "/api?q=" in html
    assert "500" in html and "200" in html


def test_untrusted_text_is_escaped(tmp_path: Path) -> None:
    html = render_report(make_report(), make_run_folder(tmp_path))
    assert EVIL not in html
    assert "&lt;script&gt;alert(" in html
    assert "<script" not in html  # the report has no script tags at all


def test_screenshot_paths_are_relative_to_the_report(tmp_path: Path) -> None:
    html = render_report(make_report(), make_run_folder(tmp_path))
    assert 'src="a/local/final.png"' in html
    assert 'src="a/live/final.png"' in html


def test_missing_screenshot_file_is_skipped(tmp_path: Path) -> None:
    make_run_folder(tmp_path)
    (tmp_path / "a" / "live" / "final.png").unlink()
    html = render_report(make_report(), tmp_path)
    assert 'src="a/local/final.png"' in html
    assert 'src="a/live/final.png"' not in html


def test_missing_run_json_still_renders(tmp_path: Path) -> None:
    html = render_report(make_report(), tmp_path)
    assert "run.json is missing" in html
    assert "Findings (1)" in html


def test_no_findings_and_no_diff_section(tmp_path: Path) -> None:
    report = make_report() | {"findings": [], "verdict": "pass"}
    html = render_report(report, tmp_path)
    assert "No problems found" in html and "Verdict: pass" in html
    assert 'id="retest"' not in html


def test_retest_diff_section(tmp_path: Path) -> None:
    fixed = {"check_id": "http_error_status", "title": "was broken", "severity": "high"}
    new = {"check_id": "slow_response", "title": f"slow {EVIL}", "severity": "low"}
    diff = {"fixed": [fixed], "still present": [], "new": [new]}
    html = render_report(make_report(), tmp_path, diff, "20260101-100000")
    assert "Retest against 20260101-100000" in html
    assert "Fixed (1)" in html and "Still present (0)" in html and "New (1)" in html
    assert "was broken" in html and EVIL not in html


def test_write_html_report_creates_file(tmp_path: Path) -> None:
    path = write_html_report(make_report(), make_run_folder(tmp_path))
    assert path == tmp_path / "report.html"
    assert path.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_css_documents_its_custom_properties_and_classes() -> None:
    css = (Path(__file__).parent.parent / "src" / "localhostage" / "static" / "base.css").read_text(encoding="utf-8")
    head = css.split("*/")[0]
    for name in ("--bg", "--sev-high", "--pass", ".finding", ".badge", "table.requests", ".shots"):
        assert name in head


@pytest.mark.browser
def test_real_run_report_renders_in_chromium(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "runs"
    with running_app("good") as local, running_app("wrong_host") as live:
        extra = f"expected_api_host: {urlsplit(live.api).netloc}\nlive_is_remote: false\n"
        config = write_config(tmp_path, local.frontend, live.frontend, extra)
        assert cli.main(["check", "--config", config, "--out", str(out)]) == 1
    assert "HTML report:" in capsys.readouterr().out

    run_dir = next(d for d in out.iterdir() if d.is_dir())  # runs/ also holds index.html; listing order differs by OS
    report = run_dir / "report.html"
    html = report.read_text(encoding="utf-8")
    assert "wrong_api_host" in html and "Verdict: fail" in html
    assert 'src="a/local/final.png"' in html and (run_dir / "a" / "local" / "final.png").is_file()

    SCREENSHOT_DIR.mkdir(exist_ok=True)
    shot = SCREENSHOT_DIR / "report-html-check.png"
    messages: list[tuple[str, str]] = []
    page_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.on("console", lambda m: messages.append((m.type, m.text)))
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.goto(report.resolve().as_uri())
            page.wait_for_load_state("load")
            widths = page.eval_on_selector_all("img", "els => els.map(e => e.naturalWidth)")
            heading = page.inner_text("h1")
            page.screenshot(path=str(shot), full_page=True)
        finally:
            browser.close()
    assert heading == "Live behaves differently from local."  # the h1 states what the run means
    assert widths and all(w > 0 for w in widths)  # every screenshot image actually loaded
    assert [m for m in messages if m[0] == "error"] == []
    assert page_errors == []
    assert shot.is_file() and shot.stat().st_size > 0


def test_findings_are_sorted_by_severity(tmp_path: Path) -> None:
    def finding(check_id: str, severity: str) -> dict:
        return {"check_id": check_id, "title": check_id, "severity": severity, "confidence": "high",
                "summary": "s", "evidence": [], "suggested_fix": ""}
    findings = [finding("c_low", "low"), finding("a_high", "high"), finding("b_info", "info"), finding("d_med", "medium")]
    html = render_report(make_report() | {"findings": findings}, tmp_path)
    positions = [html.index(f'class="check-id">{c}') for c in ("a_high", "d_med", "c_low", "b_info")]
    assert positions == sorted(positions)
    assert "4 findings, most severe first" in html
