"""What a run covered and which browser errors it saw, end to end with real servers and Chromium."""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli
from tests.test_quick_check_browser import PAGE, Site, latest

pytestmark = pytest.mark.browser

# Two scripts declare the same const, like a page that includes one shared file twice.
DUPLICATE_CONST = (b"<html><body><h1>ok</h1><script src='/a.js'></script><script src='/b.js'></script>"
                   b"<script>console.error('shared console error')</script></body></html>")
DUPLICATE_JS = b"const PLACES = [];"


@pytest.fixture
def pair() -> Iterator[tuple[Site, Site]]:
    base = {"/": (200, PAGE), "/search": (200, PAGE)}
    local, live = Site(dict(base)), Site(dict(base))
    for s in (local, live):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield local, live
    for s in (local, live):
        s.shutdown()
        s.server_close()


@pytest.fixture(autouse=True)
def empty_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def quick(tmp_path: Path, local: Site, live: Site, path: str) -> int:
    return cli.main(["check", "--local", local.url, "--live", live.url, "--path", path, "--out", str(tmp_path / "runs"), "--timeout", "5"])


def h1(html: str) -> str:
    return re.search(r'<h1 id="headline">(.*?)</h1>', html).group(1)


def test_clean_homepage_pass_says_what_it_covered(tmp_path: Path, pair: tuple[Site, Site], capsys: pytest.CaptureFixture[str]) -> None:
    assert quick(tmp_path, *pair, "/") == 0
    out = capsys.readouterr().out
    assert "Scope: 1 route checked, 0 interactions executed (/). Other routes and flows were outside this run." in out
    assert "Browser errors: none logged on either side." in out
    report, html = latest(tmp_path)
    assert report["scope"]["routes"] == ["/"] and report["verdict"] == "pass"
    assert h1(html) == "No findings on /"
    assert "Browser errors (0)" in html and "None logged on either side." in html


def test_failing_search_keeps_the_scope_and_marks_the_error_live_only(
    tmp_path: Path, pair: tuple[Site, Site], capsys: pytest.CaptureFixture[str]
) -> None:
    local, live = pair
    live.routes["/search"] = (500, b"server error")
    assert quick(tmp_path, local, live, "/search?q=rice") == 1
    out = capsys.readouterr().out
    assert "document_http_error" in out and "1 route checked, 0 interactions executed (/search?q=rice)" in out
    report, html = latest(tmp_path)
    assert h1(html) == "Live behaves differently from local."
    [error] = re.findall(r'<li class="error-one">(.*?)</li>', html, re.S)
    assert "live only" in error and "status of 500" in error and "Not seen on local." in error


def test_shared_errors_are_reported_on_a_passing_run(tmp_path: Path, pair: tuple[Site, Site], capsys: pytest.CaptureFixture[str]) -> None:
    for site in pair:
        site.routes.update({"/": (200, DUPLICATE_CONST), "/a.js": (200, DUPLICATE_JS), "/b.js": (200, DUPLICATE_JS)})
    assert quick(tmp_path, *pair, "/") == 0
    out = capsys.readouterr().out
    assert "page error, both: Identifier 'PLACES' has already been declared" in out
    assert "console error, both: shared console error" in out
    report, html = latest(tmp_path)
    assert report["verdict"] == "pass" and report["findings"] == []
    assert h1(html) == "No findings on /"
    assert html.count('<li class="error-both">') == 2 and "error-one" not in html
    for target in set(re.findall(r'href="#(problems-[^"]+)"', html)):
        assert f'id="{target}"' in html


def test_incomplete_flow_shows_the_steps_that_never_ran(tmp_path: Path, pair: tuple[Site, Site], capsys: pytest.CaptureFixture[str]) -> None:
    local, live = pair
    (tmp_path / "flow.yaml").write_text(
        'name: search\nsteps:\n  - goto: /search\n  - click: "#missing"\n  - fill: {selector: "#q", value: rice}\n'
        '  - wait_for: "#results"\n', encoding="utf-8")
    (tmp_path / "localhostage.yaml").write_text(f"local_url: {local.url}\nlive_url: {live.url}\nflow: flow.yaml\n", encoding="utf-8")
    assert cli.main(["check", "--config", "localhostage.yaml", "--out", "runs", "--timeout", "2"]) == 2
    out = capsys.readouterr().out
    assert "Scope: 1 route checked, 0 interactions executed (/search). Only the 4 steps of the flow 'search' were run" in out
    assert "Not run: variant 'default': steps 3-4 not run on local or live (it stopped at step 2, click:" in out
    report, html = latest(tmp_path)
    assert report["verdict"] == "incomplete"
    assert h1(html) == "Comparison incomplete: part of the flow was not compared."
    assert "Not run: variant &#39;default&#39;: steps 3-4 not run on local or live" in html
