"""Use the built ZIP the way somebody without developer tools does, and stop at the first thing that is wrong.

    venv\\Scripts\\python packaging\\windows\\check.py dist\\LocalHostage-<version>-windows-x64.zip

The ZIP is extracted to a new folder with a space in its path. The launcher gets a new, empty user profile and a PATH with
Windows only, so an installed Python, Git, Node or Playwright browser cannot help it. This script itself runs in the
repo's venv and only clicks through the dashboard. If port 8000 is free it also checks that the dashboard takes it.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

PAGE = "<!doctype html><title>Search</title><h1>Trail search</h1><p id=r>loading</p><button id=go>Go</button><script>{js}</script>"
GOOD = "r.textContent='3 trails'; go.onclick=()=>{r.textContent='Pine Ridge'}"
BAD = "const data={}; r.textContent=data.trails.join(', ')"
SETTINGS = {"PLAYWRIGHT_BROWSERS_PATH": r"C:\nowhere", "PYTHONHOME": r"C:\nowhere", "PYTHONPATH": r"C:\nowhere"}  # what an unlucky PC could have set


def expect(ok: object, what: str) -> None:
    if not ok:
        raise SystemExit(f"FAIL: {what}")
    print(f"ok: {what}", flush=True)


def fixture(js: str, port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            found = self.path in ("/search", "/")
            self.send_response(200 if found else 204)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if found:
                self.wfile.write(PAGE.replace("{js}", self.server.js).encode())  # type: ignore[attr-defined]

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.js = js  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Friend:
    """A user profile that has never seen LocalHostage, and the extracted folder in its Downloads."""

    def __init__(self, archive: Path, root: Path) -> None:
        self.home, windows = root / "My Friend", os.environ["SystemRoot"]
        self.app, self.data, self.opened = self.home / "Downloads" / "LocalHostage", self.home / "LocalHostage", root / "opened.txt"
        self.started: list[subprocess.Popen[str]] = []
        for folder in ("Downloads", r"AppData\Local\Temp", r"AppData\Roaming"):
            (self.home / folder).mkdir(parents=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(self.home / "Downloads")
        for file in [f for f in self.app.rglob("*") if f.is_file()]:  # what Explorer writes on files from a downloaded ZIP
            Path(f"{file}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
        browser = root / "browser.cmd"  # stands in for the default browser and notes what it was asked to open
        browser.write_text(f'@echo %1>>"{self.opened}"\n')
        keep = {k: os.environ[k] for k in ("SystemRoot", "SystemDrive", "ComSpec", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE") if k in os.environ}
        local = self.home / r"AppData\Local"
        self.env = {**keep, **SETTINGS, "PATH": rf"{windows}\System32;{windows}", "USERPROFILE": str(self.home), "LOCALAPPDATA": str(local), "TEMP": str(local / "Temp"),
                    "TMP": str(local / "Temp"), "APPDATA": str(self.home / r"AppData\Roaming"), "BROWSER": f'"{browser.as_posix()}" %s'}

    def command(self, *args: object, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([self.app / "LocalHostage.exe", *map(str, args)], env=self.env, cwd=cwd or self.home, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)

    def urls(self) -> list[str]:
        return self.opened.read_text().split() if self.opened.exists() else []

    def launch(self, *args: object) -> tuple[subprocess.Popen[str], str]:
        """Start it and wait for the page it opens."""
        before, log = len(self.urls()), self.opened.with_name(f"log{len(self.urls())}.txt")
        started = time.monotonic()
        with log.open("w") as out:
            process = subprocess.Popen([self.app / "LocalHostage.exe", *map(str, args)], env=self.env, cwd=self.home, stdin=subprocess.DEVNULL, stdout=out, stderr=out, text=True)
        self.started.append(process)
        while len(self.urls()) == before and process.poll() is None and time.monotonic() - started < 90:
            time.sleep(0.2)
        expect(len(self.urls()) == before + 1, f"it opened one page after {time.monotonic() - started:.1f} s\n{log.read_text(encoding='utf-8')}")
        return process, self.urls()[-1]


def programs(folder: Path) -> set[str]:
    """Every program that runs from the extracted folder."""
    query = "Get-CimInstance Win32_Process | ForEach-Object { $_.ExecutablePath }"
    lines = subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True).stdout.splitlines()
    return {Path(line).name.lower() for line in lines if line.lower().startswith(str(folder).lower())}


def close(process: subprocess.Popen[str]) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    process.wait()


def result(page: Page, verdict: str, what: str) -> str:
    page.wait_for_selector(".verdict", timeout=120_000)
    shown = page.locator(".verdict").inner_text()
    expect(shown == verdict, f"{what}: {shown}")
    return page.url


def first_visit(friend: Friend, page: Page, url: str, local: ThreadingHTTPServer, live: ThreadingHTTPServer) -> str:
    page.goto(url)
    expect(page.get_by_role("button", name="Run comparison").is_visible() and url.startswith("http://127.0.0.1:"), f"New check is at {url}")
    for name, value in (("local", f"http://localhost:{local.server_port}"), ("live", f"http://127.0.0.1:{live.server_port}"), ("path", "/search")):
        page.fill(f"#{name}", value)
    seen: set[str] = set()
    watching = threading.Event()

    def watch() -> None:
        while not watching.is_set():
            seen.update(programs(friend.app))

    watcher = threading.Thread(target=watch)
    watcher.start()
    page.get_by_role("button", name="Run comparison").click()
    failed = result(page, "Fail", "the comparison with the broken live page")
    watching.set()
    watcher.join()
    expect("Cannot read properties of undefined" in page.content(), "the result names the live JavaScript error")
    expect({"localhostage.exe", "python.exe", "node.exe", "chrome-headless-shell.exe"} <= seen, f"it ran on what is in the ZIP: {', '.join(sorted(seen))}")
    live.js = GOOD  # type: ignore[attr-defined]
    page.goto(failed.replace("overview", "retest"))
    page.get_by_role("button", name="Retest").click()
    result(page, "Pass", "the retest after the fix")
    expect(len(list((friend.data / "runs").glob("*/report.json"))) == 2, f"both runs are in {friend.data / 'runs'}")
    expect(not (friend.home / r"AppData\Local\ms-playwright").exists(), "no browser was downloaded")
    return failed


def saved_flows(friend: Friend, page: Page, local: ThreadingHTTPServer, live: ThreadingHTTPServer) -> None:
    flags = ("--local", f"http://localhost:{local.server_port}", "--live", f"http://127.0.0.1:{live.server_port}", "--path", "/search", "--result", "#r")
    made = friend.command("save-flow", "--name", "trails", *flags, cwd=friend.data)
    expect(made.returncode == 0 and "It is in the dashboard now" in made.stdout, "a flow is saved")
    process, url = friend.launch()
    page.goto(url)
    page.get_by_role("button", name="Run trails").click()
    result(page, "Pass", "the saved flow from the dashboard")
    close(process)
    project = friend.home / "my project"
    project.mkdir()
    shutil.move(friend.data / "localhostage.yaml", project / "localhostage.yaml")
    shutil.move(friend.data / "flows", project / "flows")
    process, url = friend.launch(project)
    page.goto(url)
    page.get_by_role("button", name="Run trails").click()
    result(page, "Pass", "the saved flow of a project folder that was dropped on it")
    close(process)


def failures(friend: Friend, root: Path) -> None:
    opened = len(friend.urls())
    browser = next(friend.app.glob("browsers/*/*/chrome-headless-shell.exe"))
    browser.rename(browser.with_suffix(".gone"))
    broken = friend.command()
    expect(broken.returncode == 1 and "did not start" in broken.stderr and "Extract the ZIP again" in broken.stderr, f"a missing browser is said: {broken.stderr.strip()}")
    browser.with_suffix(".gone").rename(browser)
    alone = root / "alone"
    alone.mkdir()
    shutil.copy(friend.app / "LocalHostage.exe", alone)
    lost = subprocess.run([alone / "LocalHostage.exe"], env=friend.env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    expect(lost.returncode == 1 and "Extract the whole ZIP first" in lost.stderr, f"an exe without its files is said: {lost.stderr.strip()}")
    expect(len(friend.urls()) == opened, "neither opened a page")


def main(archive: Path) -> None:
    with archive.open("rb") as f:
        print(f"{archive.name}\nsha256 {hashlib.file_digest(f, 'sha256').hexdigest()}")
    root = Path(tempfile.mkdtemp(prefix="LocalHostage check "))
    friend, local, live = Friend(archive, root), fixture(GOOD), fixture(BAD)
    try:
        expect(" " in str(friend.app) and not friend.data.exists(), f"extracted to {friend.app}")
        with sync_playwright() as p:
            page = p.chromium.launch().new_page()
            process, url = friend.launch()
            failed = first_visit(friend, page, url, local, live)
            again = friend.command()
            expect(again.returncode == 0 and friend.urls()[-1] == url, "a second start opens the one that is running")
            close(process)
            try:
                other = fixture(GOOD, 8000)
            except OSError:
                other = None  # another program has it already, which is the same test
            process, url = friend.launch()
            page.goto(url)
            expect(":8000/" not in url and "Run comparison" in page.content(), f"with port 8000 taken it opened its own page at {url}")
            page.goto(re.sub(r"^http://[^/]+/", url, failed))
            result(page, "Fail", "the first run after a restart")
            close(process)
            if other:
                other.shutdown()
                other.server_close()
            saved_flows(friend, page, local, live)
        failures(friend, root)
        print("ALL OK")
    finally:
        for process in friend.started:
            if process.poll() is None:
                close(process)
        time.sleep(1)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
