"""Smoke test of an installed LocalHostage wheel, using only the built-in demo apps.

Run it with the python of the venv the wheel was installed into, from a folder outside
the checkout, with -I so the checkout can never end up on sys.path:

    <venv python> -I smoke_installed.py <empty runs folder>
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata, resources
from pathlib import Path

ASSETS = [
    "templates/report.html.j2", "templates/index.html.j2", "templates/_brand.html.j2", "templates/_scope.html.j2",
    "templates/dash/base.html.j2", "templates/dash/run.html.j2", "templates/dash/home.html.j2",
    "templates/dash/_overview.html.j2", "templates/dash/_trace.html.j2", "templates/dash/_requests.html.j2",
    "templates/dash/_steps.html.j2", "templates/dash/_retest.html.j2",
    "static/base.css", "static/report.css", "static/index.css", "static/dashboard.css", "demo_apps/demo.flow.yaml",
]


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


def check_install() -> None:
    import localhostage

    where = Path(localhostage.__file__).resolve()
    site = Path(sysconfig.get_paths()["purelib"]).resolve()
    if not where.is_relative_to(site):
        fail(f"localhostage was imported from {where}, not from site-packages {site}")
    print(f"ok: localhostage {localhostage.__version__} imported from {where}")
    package = resources.files("localhostage")
    missing = [a for a in ASSETS if not package.joinpath(a).is_file()]
    if missing:
        fail(f"package files missing from the installed wheel: {missing}")
    print(f"ok: {len(ASSETS)} templates, stylesheets and demo files are installed")
    check_license()


def check_license() -> None:
    dist = metadata.distribution("localhostage")
    files = [f for f in dist.files or [] if f.name == "LICENSE"]
    if not files or "MIT License" not in files[0].read_text(encoding="utf-8"):
        fail("the MIT LICENSE file is not in the installed wheel's metadata folder")
    if dist.metadata.get("License-Expression") != "MIT":
        fail(f"wheel metadata License-Expression is {dist.metadata.get('License-Expression')!r}, expected 'MIT'")
    print(f"ok: LICENSE installed at {files[0]} (License-Expression: MIT)")


def cli(*args: str, expect: int) -> str:
    exe = Path(sys.executable).parent / ("localhostage.exe" if sys.platform == "win32" else "localhostage")
    result = subprocess.run([str(exe), *args], capture_output=True, text=True, encoding="utf-8")
    output = result.stdout + result.stderr
    print(f"$ localhostage {' '.join(args)}  -> exit {result.returncode}")
    if result.returncode != expect:
        fail(f"expected exit {expect}, got {result.returncode}. Output:\n{output}")
    return output


def group(text: str, name: str) -> tuple[int, str]:
    m = re.search(rf"^{name} \((\d+)\):\n((?:  .*\n?)*)", text, re.MULTILINE)
    if not m:
        fail(f"retest output has no '{name}' group:\n{text}")
    return int(m.group(1)), m.group(2)


def check_html(path: Path) -> None:
    if not path.is_file():
        fail(f"{path} was not written")
    html = path.read_text(encoding="utf-8")
    # the stylesheets are inlined from the package, so the page must not depend on files next to it
    if "<style>" not in html or "--ink:" not in html:
        fail(f"{path} has no inlined LocalHostage CSS")
    if 'rel="stylesheet"' in html or "<script" in html:
        fail(f"{path} links a stylesheet or has a script; the report should be self-contained")


def check_runs(runs: Path) -> None:
    dirs = sorted(d for d in runs.iterdir() if d.is_dir())
    if len(dirs) != 3:
        fail(f"expected 3 run folders in {runs}, found {[d.name for d in dirs]}")
    expected = [("pass", "none", []), ("fail", "wrong_host", ["wrong_api_host"]), ("fail", "wrong_host", ["wrong_api_host"])]
    for d, (verdict, demo, checks) in zip(dirs, expected):
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        got = (report["verdict"], report.get("demo", {}).get("broken"), [f["check_id"] for f in report["findings"]])
        if got != (verdict, demo, checks):
            fail(f"{d.name}/report.json has {got}, expected {(verdict, demo, checks)}")
        check_html(d / "report.html")
        print(f"ok: {d.name} report.json ({verdict}, {checks or 'no findings'}) and report.html")
    check_html(runs / "index.html")
    print("ok: runs index.html")


def start_site(status: int = 200) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            body = b"<html><body><h1>Smoke page</h1></body></html>"
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def url_of(server: ThreadingHTTPServer) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def closed_port_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


def ci(out: Path, *args: str, expect: int, verdict: str) -> dict:
    """Run `check --ci` by name, found on PATH like a user's shell would, from the current folder."""
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")}
    # Windows looks a bare program name up in this process's PATH, not in env's, so find it first
    exe = shutil.which("localhostage", path=env["PATH"])
    if exe is None or Path(exe).parent != Path(sys.executable).parent:
        fail(f"the localhostage command was not found next to {sys.executable} (found: {exe})")
    cmd = [exe, "check", "--ci", "--out", str(out), "--timeout", "5", *args]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    print(f"$ localhostage check --ci ...  -> exit {result.returncode}")
    if result.returncode != expect:
        fail(f"check --ci expected exit {expect}, got {result.returncode}. Output:\n{result.stdout}{result.stderr}")
    try:
        data = json.loads(result.stdout)  # stdout must be exactly one JSON object
    except ValueError:
        fail(f"check --ci stdout is not one JSON object:\n{result.stdout}")
    if data.get("verdict") != verdict or data.get("exit_code") != expect:
        fail(f"summary has verdict={data.get('verdict')!r} exit_code={data.get('exit_code')!r}, "
             f"expected {verdict!r} and {expect}")
    summary = out.parent / f"summary-{out.name}.json"
    summary.write_text(result.stdout, encoding="utf-8")  # what `> ci-out/summary.json` does in the example workflow
    if json.loads(summary.read_text(encoding="utf-8")) != data:
        fail(f"{summary} does not hold the summary that was printed")
    print(f"ok: --ci exit {expect}, verdict {verdict}, stdout is one JSON object, summary file written")
    return data


def check_ci_path(work: Path) -> None:
    local, good, bad = start_site(), start_site(), start_site(status=500)
    try:
        ci(work / "pass", "--local", url_of(local), "--live", url_of(good), expect=0, verdict="pass")
        data = ci(work / "fail", "--local", url_of(local), "--live", url_of(bad), expect=1, verdict="fail")
        if not data.get("findings"):
            fail("the failing --ci run has no findings in its summary")
        ci(work / "blocked", "--local", url_of(local), "--live", closed_port_url(), expect=2, verdict="blocked")
        ci(work / "invalid", "--local", "not a url", "--live", "also not a url", expect=2, verdict="blocked")
    finally:
        for server in (local, good, bad):
            server.shutdown()
            server.server_close()


def main() -> None:
    if len(sys.argv) != 2:
        fail("usage: smoke_installed.py <empty runs folder>")
    runs = Path(sys.argv[1]).resolve()
    if runs.exists() and any(runs.iterdir()):
        fail(f"{runs} is not empty")
    check_install()

    import localhostage

    out = cli("--version", expect=0)
    if out.strip() != f"localhostage {localhostage.__version__}":
        fail(f"--version printed {out.strip()!r}")
    out = cli("demo", "--broken", "none", "--out", str(runs), expect=0)
    if "No findings." not in out:
        fail(f"demo --broken none did not print 'No findings.':\n{out}")
    out = cli("demo", "--broken", "wrong_host", "--out", str(runs), expect=1)
    if "wrong_api_host" not in out:
        fail(f"demo --broken wrong_host did not report wrong_api_host:\n{out}")
    out = cli("retest", "--out", str(runs), expect=1)
    still, body = group(out, "Still present")
    if still != 1 or "wrong_api_host" not in body or group(out, "Fixed")[0] != 0 or group(out, "New")[0] != 0:
        fail(f"retest did not keep wrong_api_host as the only, still present finding:\n{out}")
    print("ok: retest lists wrong_api_host as still present")
    check_runs(runs)
    check_ci_path(runs.parent / "ci")
    print("PASS")


if __name__ == "__main__":
    main()
