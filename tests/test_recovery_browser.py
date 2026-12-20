"""check, then retest the same run while the live server returns 500, redirects elsewhere, or recovers."""
from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from localhostage import cli
from localhostage.runs import list_run_dirs

RESULTS = b"<html><body><h1>Stays</h1><p class='count'><strong>11</strong> stays</p></body></html>"
ERROR = b"<html><body><h1>Server Error (500)</h1></body></html>"
FLOW = """\
name: search
steps:
  - goto: "/search?city=Mumbai"
  - wait_for: ".count strong"
  - capture: {name: count, selector: ".count strong"}
"""


def make_handler(state: dict[str, str]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def _send(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            mode = state["search"]
            if self.path.startswith("/search") and mode == "redirect":
                self.send_response(302)
                self.send_header("Location", "/other" + self.path[len("/search"):])
                self.end_headers()
            elif self.path.startswith("/search") and mode == "500":
                self._send(500, ERROR)
            else:
                self._send(200, RESULTS)  # home, /search when healthy, /other

    return Handler


@pytest.fixture
def serve() -> Iterator:
    servers: list[ThreadingHTTPServer] = []

    def start(state: dict[str, str]) -> str:
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def group(text: str, name: str) -> tuple[int, str]:
    """Count and body of one group in the retest output."""
    m = re.search(rf"^{name} \((\d+)\):\n((?:  .*\n?)*)", text, re.MULTILINE)
    assert m, f"no {name!r} group in:\n{text}"
    return int(m.group(1)), m.group(2)


def newest_html(out: Path) -> str:
    return (list_run_dirs(out)[-1] / "report.html").read_text(encoding="utf-8")


@pytest.mark.browser
def test_retest_calls_a_document_500_fixed_only_after_the_page_loads_at_the_same_url(
    tmp_path: Path, serve, capsys: pytest.CaptureFixture[str]
) -> None:
    live_state = {"search": "500"}
    local, live = serve({"search": "200"}), serve(live_state)
    flow = tmp_path / "search.flow.yaml"
    flow.write_text(FLOW, encoding="utf-8")
    config = tmp_path / "localhostage.yaml"
    config.write_text(f"local_url: {local}\nlive_url: {live}\nflow: {flow}\n", encoding="utf-8")
    out = tmp_path / "runs"
    assert cli.main(["check", "--config", str(config), "--out", str(out), "--timeout", "5"]) == 1
    first = str(list_run_dirs(out)[-1])
    capsys.readouterr()

    # live now redirects the search to another page that loads: the error is gone, but not proven fixed
    live_state["search"] = "redirect"
    # exit code comes from the new findings only: the redirect itself is a new medium difference
    assert cli.main(["retest", first]) == 1
    text = capsys.readouterr().out
    assert group(text, "Fixed")[0] == 0
    new_count, new_body = group(text, "New")
    assert new_count == 1 and "redirect_differs" in new_body
    count, body = group(text, "Not verified")
    reason = f"live step 1 ended at {live}/other?city=Mumbai, not at {live}/search?city=Mumbai as before"
    assert count == 1 and "document_http_error" in body and f"why: {reason}" in body
    html = newest_html(out)
    assert "Not verified (1)" in html and f"Why: {reason}" in html

    # still a 500: still present, whatever the request id or time
    live_state["search"] = "500"
    assert cli.main(["retest", first]) == 1
    text = capsys.readouterr().out
    count, body = group(text, "Still present")
    assert count == 1 and "document_http_error" in body
    assert group(text, "Fixed")[0] == 0 and group(text, "Not verified")[0] == 0 and group(text, "New")[0] == 0

    # the same URL loads with 200 on both sides: fixed
    live_state["search"] = "200"
    assert cli.main(["retest", first]) == 0
    text = capsys.readouterr().out
    count, body = group(text, "Fixed")
    assert count == 1 and "document_http_error" in body
    assert group(text, "Not verified")[0] == 0 and group(text, "Still present")[0] == 0
    html = newest_html(out)
    assert "Fixed (1)" in html and "Not verified (0)" in html
