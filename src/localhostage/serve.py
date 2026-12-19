from __future__ import annotations

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from localhostage.index_html import write_index

HOST = "127.0.0.1"
DEFAULT_PORT = 8000


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def make_server(out_dir: str | Path, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Server for the runs folder. Port 0 picks a free port. Raises OSError if the port is taken."""
    handler = partial(QuietHandler, directory=str(out_dir))
    return ThreadingHTTPServer((HOST, port), handler)


def run_serve(out_dir: str, port: int = DEFAULT_PORT) -> int:
    if not Path(out_dir).is_dir():
        print(f"error: No runs folder at {out_dir}. Run `localhostage check` first.", file=sys.stderr)
        return 2
    write_index(out_dir)
    try:
        server = make_server(out_dir, port)
    except (OSError, OverflowError) as e:
        print(f"error: Cannot use port {port} ({e}). Pick another with --port.", file=sys.stderr)
        return 2
    print(f"Serving {out_dir} at http://{HOST}:{server.server_port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
