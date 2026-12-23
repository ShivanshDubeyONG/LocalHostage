"""What LocalHostage.exe starts in the Windows package: the dashboard, opened in the user's own browser once it answers.

Everything it writes goes to a LocalHostage folder in the user's folder, never next to the program. Saved flows are read
from there too, or from a project folder given as the only argument.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

from playwright.sync_api import sync_playwright

from localhostage import __version__
from localhostage.dashboard.server import HOST, DashboardServer
from localhostage.index_html import write_index
from localhostage.packaged import browser_help
from localhostage.serve import DEFAULT_PORT, make_server

PORTS_TRIED = 20
RUNNING_FILE = "running.json"  # the port and token of a dashboard that is open, so a second start can find it


def data_dir() -> Path:
    return Path.home() / "LocalHostage"


def answers(port: int, token: str) -> bool:
    """Whether the page at this port is the dashboard with this token. Another program there cannot know the token."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a proxy has no business with 127.0.0.1
    try:
        with direct.open(f"http://{HOST}:{port}/", timeout=5) as page:
            return bool(token) and token in page.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return False


def already_open(data: Path) -> str:
    """The address of a LocalHostage that is still running, or ''. A file left behind by a closed one is ignored."""
    try:
        saved = json.loads((data / RUNNING_FILE).read_text(encoding="utf-8"))
        port, token = int(saved["port"]), str(saved["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return f"http://{HOST}:{port}/" if answers(port, token) else ""


def in_use(port: int) -> bool:
    """Whether anything answers here. Windows lets a second program bind 127.0.0.1 beside one that listens on every address."""
    for host in (HOST, "localhost"):
        try:
            socket.create_connection((host, port), timeout=0.5).close()
            return True
        except OSError:
            continue
    return False


def free_server(runs: Path, flows: Path, first: int = DEFAULT_PORT) -> DashboardServer:
    """A server on the first free port from 8000 on, or on any free one after twenty tries."""
    for port in range(first, first + PORTS_TRIED):
        if in_use(port):
            continue
        try:
            return make_server(runs, port, flows)
        except OSError:
            continue
    return make_server(runs, 0, flows)


def browser_problem() -> str:
    """Start the bundled browser once. '' when it works, else the first line of what went wrong."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            browser.new_page().goto("data:text/html,ok")
            browser.close()
    except Exception as e:  # a missing driver is a plain OSError, a missing browser a Playwright one
        return (str(e).strip().splitlines() or [type(e).__name__])[0]
    return ""


def _fail(message: str) -> int:
    print(f"\nLocalHostage could not start.\n{message}", file=sys.stderr)
    return 1


def _run(server: DashboardServer, data: Path, flows: Path) -> int:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url, state = f"http://{HOST}:{server.server_port}/", data / RUNNING_FILE
    if not answers(server.server_port, server.token):
        return _fail(f"The dashboard does not answer at {url}. A firewall or security program may be blocking it.")
    state.write_text(json.dumps({"port": server.server_port, "token": server.token}), encoding="utf-8")
    if server.server_port != DEFAULT_PORT:
        print(f"Port {DEFAULT_PORT} is used by another program, so this is on port {server.server_port}.")
    print(f"\nDashboard:    {url}\nRuns:         {data / 'runs'}\nSaved flows:  {flows}\n\nKeep this window open. Close it to stop LocalHostage.", flush=True)
    if not webbrowser.open(url):
        print("Your browser did not open by itself. Copy the dashboard address into it.", flush=True)
    try:
        while thread.is_alive():
            thread.join(1)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        state.unlink(missing_ok=True)
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    data = data_dir()
    flows = Path(argv[0]).resolve() if argv else data
    print(f"LocalHostage {__version__}", flush=True)
    if not flows.is_dir() and argv:
        return _fail(f"There is no folder {flows}.")
    try:
        (data / "runs").mkdir(parents=True, exist_ok=True)
        write_index(data / "runs")
        os.chdir(flows)  # a config may name its flow file relative to its own folder
    except OSError as e:
        return _fail(f"Cannot write to {data} ({e.strerror or e}). LocalHostage keeps its runs there.")
    if url := already_open(data):
        if argv:
            return _fail(f"It is already running at {url}. Close its window first, then open {flows} again.")
        print(f"It is already running at {url}")
        webbrowser.open(url)
        return 0
    print("Checking the browser that comes with it...", flush=True)
    if problem := browser_problem():
        return _fail(f"The browser that comes with it did not start: {problem}\n{browser_help()}")
    return _run(free_server(data / "runs", flows), data, flows)


if __name__ == "__main__":
    sys.exit(main())
