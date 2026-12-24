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
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata, resources
from pathlib import Path

ASSETS = [
    "templates/report.html.j2", "templates/index.html.j2", "templates/_brand.html.j2", "templates/_scope.html.j2",
    "templates/dash/base.html.j2", "templates/dash/run.html.j2", "templates/dash/home.html.j2",
    "templates/dash/_overview.html.j2", "templates/dash/_requests.html.j2",
    "templates/dash/_steps.html.j2", "templates/dash/_retest.html.j2", "templates/dash/_compare.html.j2",
    "templates/dash/_artwork.html.j2", "templates/dash/history.html.j2", "templates/dash/demos.html.j2",
    "templates/dash/_runs.html.j2", "templates/dash/job.html.j2", "templates/dash/message.html.j2", "templates/dash/_retest_form.html.j2",
    "startup_retry.py", "startup_recovery.py", "run_label.py", "demo_catalog.py", "dashboard/saved_flows.py",
    "static/base.css", "static/workbench.css", "static/report.css", "static/index.css", "static/dashboard.css", "static/run.css", "demo_apps/demo.flow.yaml",
    "bundle_refs.py", "site_name.py", "dashboard/projects.py", "dashboard/waiting.py", "packaged.py", "desktop.py", "window_backend.py",
]

# markup and CSS each dashboard page must have; tests/test_smoke_script.py holds this against the current pages
HOME_HAS = ["page-new", "Run comparison", ".poster"]
RUN_HAS = {
    "overview": ['class="compare"', 'data-side="Local"', 'data-side="Live"'],
    "requests": ['aria-labelledby="h-req-1"'],
    "steps": ['aria-labelledby="h-steps-1"'],
    "retest": ['aria-labelledby="h-diff"', 'aria-labelledby="h-retest"'],
}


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


def start_flaky(script: list[int], after: int = 200) -> ThreadingHTTPServer:
    """A site whose i-th request for / gets script[i], then `after`. Counts the requests in server.root_hits."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            status = 404
            if self.path.split("?")[0] == "/":
                with self.server.lock:  # type: ignore[attr-defined]
                    i = self.server.root_hits  # type: ignore[attr-defined]
                    self.server.root_hits += 1  # type: ignore[attr-defined]
                status = script[i] if i < len(script) else after
            body = b"<html><body><h1>Smoke page</h1></body></html>"
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.root_hits, server.lock = 0, threading.Lock()  # type: ignore[attr-defined]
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


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.read().decode("utf-8")


def check_page(name: str, html: str, expected: list[str]) -> None:
    missing = [text for text in expected if text not in html]
    if missing:
        fail(f"the installed {name} page does not have {missing}")
    if "<script" in html:
        fail(f"the installed {name} page contains a script")


def check_dashboard(runs: Path) -> None:
    """Start the installed `localhostage serve` on a free port and fetch real pages from it."""
    exe = Path(sys.executable).parent / ("localhostage.exe" if sys.platform == "win32" else "localhostage")
    port = int(closed_port_url().rsplit(":", 1)[1])
    proc = subprocess.Popen([str(exe), "serve", "--port", str(port), "--out", str(runs)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                home = get(base + "/")
                break
            except OSError:
                if proc.poll() is not None:
                    fail(f"localhostage serve exited with {proc.returncode}:\n{proc.stdout.read()}")
                time.sleep(0.2)
        else:
            fail("the installed dashboard did not answer on " + base)
        check_page("New check", home, HOME_HAS)
        run = sorted(p.name for p in runs.iterdir() if (p / "report.json").is_file())[-1]
        for tab, expected in RUN_HAS.items():
            check_page(tab, get(f"{base}/runs/{run}/{tab}"), expected)
        print(f"ok: installed dashboard served New check and the {len(RUN_HAS)} tabs of {run}")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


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


def check_startup_retry(work: Path) -> None:
    """--retry-live-once on the installed CLI: one recovered case, one persistent failure, one status it must not retry."""
    cases = [  # name, live script, live status after the script, expected result, first and second status
        ("recovered", [503], 200, "recovered", [503, 200]),
        ("persistent", [], 503, "failed_again", [503, 503]),
        ("not_retried", [429], 200, "not_retried", [429]),
    ]
    for name, script, after, result, statuses in cases:
        local, live = start_site(), start_flaky(script, after)
        try:
            data = ci(work / name, "--local", url_of(local), "--live", url_of(live), "--retry-live-once",
                      expect=1, verdict="fail")
        finally:
            for server in (local, live):
                server.shutdown()
                server.server_close()
        retry = data.get("startup_retry", {})
        variants = retry.get("variants") or [{}]
        got = (retry.get("enabled"), variants[0].get("result"), [a.get("status") for a in variants[0].get("attempts", [])])
        if got != (True, result, statuses):
            fail(f"{name}: startup_retry in the --ci summary is {got}, expected {(True, result, statuses)}")
        if "://" in json.dumps(retry):
            fail(f"{name}: the startup_retry part of the --ci summary contains a URL")
        replay = json.loads(next((work / name).glob("2*/replay.json")).read_text(encoding="utf-8"))
        if replay.get("retry_live_once") is not True:
            fail(f"{name}: replay.json does not record retry_live_once")
        print(f"ok: --retry-live-once {name}: exit 1 kept, result {result}, attempts {statuses}, replay.json records the flag")
    local, plain = start_site(), start_flaky([], 200)
    try:
        ci(work / "no_flag", "--local", url_of(local), "--live", url_of(plain), expect=0, verdict="pass")
    finally:
        for server in (local, plain):
            server.shutdown()
            server.server_close()
    if "startup_retry" in (work / "summary-no_flag.json").read_text(encoding="utf-8"):
        fail("a check without --retry-live-once has startup_retry in its summary")
    print("ok: without the flag there is no startup_retry in the summary")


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
    check_dashboard(runs)
    check_ci_path(runs.parent / "ci")
    check_startup_retry(runs.parent / "retry")
    print("PASS")


if __name__ == "__main__":
    main()
