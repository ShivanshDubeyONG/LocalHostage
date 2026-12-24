"""What the installed Windows app runs behind its window: the dashboard of desktop.py, without a console.

It tells the window what happens in lines of JSON on stdout: {"ready": url}, {"failed": message} or {"browser": message}.
It has no life of its own: when the window closes, stdin ends and the server stops.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import IO

from localhostage import desktop
from localhostage.index_html import write_index
from localhostage.packaged import browser_help


def tell(**message: str) -> None:
    print(json.dumps(message), flush=True)


def _failed(message: str) -> int:
    tell(failed=message)
    return 1


def _check_browser() -> None:
    """New check is usable while this runs. A broken browser is said now, not after the first comparison."""
    if problem := desktop.browser_problem():
        tell(browser=f"The browser that runs the comparisons did not start. {browser_help()}\n\n{problem}")


def main(argv: list[str] | None = None, window: IO[str] | None = None) -> int:
    argv, window = sys.argv[1:] if argv is None else argv, window or sys.stdin
    data = desktop.data_dir()
    flows = Path(argv[0]).resolve() if argv else data
    if argv and not flows.is_dir():
        return _failed(f"There is no folder {flows}.")
    try:
        (data / "runs").mkdir(parents=True, exist_ok=True)
        write_index(data / "runs")
        os.chdir(flows)  # a config may name its flow file relative to its own folder
    except OSError as e:
        return _failed(f"Cannot write to {data} ({e.strerror or e}). LocalHostage keeps its runs there.")
    try:
        server = desktop.free_server(data / "runs", flows)
    except OSError as e:
        return _failed(f"No free port was found for the dashboard ({e.strerror or e}).")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if not desktop.answers(server.server_port, server.token):
        return _failed("The dashboard does not answer on this PC. A firewall or security program may be blocking it.")
    tell(ready=f"http://{desktop.HOST}:{server.server_port}/")
    threading.Thread(target=_check_browser, daemon=True).start()
    window.read()  # nothing is ever sent, so this returns when the window is gone
    server.shutdown()
    server.server_close()
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)  # a comparison that still runs must not keep the program open
