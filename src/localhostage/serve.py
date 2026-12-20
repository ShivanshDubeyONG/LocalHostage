"""`localhostage serve`: the dashboard on 127.0.0.1 (see dashboard/server.py)."""
from __future__ import annotations

import sys
from pathlib import Path

from localhostage.dashboard.server import HOST, DashboardServer
from localhostage.index_html import write_index

DEFAULT_PORT = 8000


def make_server(out_dir: str | Path, port: int = DEFAULT_PORT, flows_dir: str | Path = ".") -> DashboardServer:
    """Port 0 picks a free port. Raises OSError if the port is taken."""
    return DashboardServer(Path(out_dir), Path(flows_dir).resolve(), port)


def run_serve(out_dir: str, port: int = DEFAULT_PORT) -> int:
    try:
        Path(out_dir).mkdir(parents=True, exist_ok=True)  # a first-time user starts with no runs
        write_index(out_dir)
        server = make_server(out_dir, port)
    except (OSError, OverflowError) as e:
        print(f"error: Cannot use port {port} ({e}). Pick another with --port.", file=sys.stderr)
        return 2
    print(f"Dashboard at http://{HOST}:{server.server_port}/ (runs in {out_dir}, saved flows from {Path.cwd()}). Ctrl+C stops it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
