"""Install the built setup, use the app from its Start menu entry, break it, update it, and uninstall it.

    venv\\Scripts\\python packaging\\windows\\check_installer.py dist\\LocalHostage-<version>-windows-x64-setup[-unsigned].exe

It installs for the user who runs it, without administrator rights, and removes it again. Runs and flows go to a new, empty
user folder, so the real ones are not touched. It opens one tab in your own browser. It stops if LocalHostage is already
installed. For the last word, run the same file by hand on a Windows PC that has never seen LocalHostage.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

from playwright.sync_api import Page, Playwright, sync_playwright

import windows_ui as ui
from check import BAD, GOOD, SETTINGS, expect, fixture

KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C1B7B0E-6B0B-4B7E-9C53-0E8F6D1C2A41}_is1"
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "LocalHostage"
CACHE = Path(os.environ["LOCALAPPDATA"]) / "LocalHostage" / "WebView2"
START = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"
DEBUG_PORT = 9333


def installed() -> dict[str, str]:
    """The entry Windows shows under Installed apps."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return {name: str(winreg.QueryValueEx(key, name)[0]) for name in ("DisplayName", "DisplayVersion", "Publisher", "UninstallString")}
    except OSError:
        return {}


def run_setup(setup: Path) -> None:
    started = time.monotonic()
    code = subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]).returncode
    entry = installed()
    expect(code == 0 and entry, f"installed in {time.monotonic() - started:.0f} s: {entry.get('DisplayName')} {entry.get('DisplayVersion')}, {entry.get('Publisher')}")


def uninstall() -> None:
    subprocess.run([installed()["UninstallString"].strip('"'), "/VERYSILENT", "/SUPPRESSMSGBOXES"])
    expect(ui.wait(lambda: not installed() and not APP.exists(), 60), "uninstalled, nothing left in its folder")


def open_app(**extra: str) -> tuple[int, int]:
    """Open the Start menu entry the way Explorer does. Returns the process and its window."""
    before = os.environ.copy()
    os.environ.update(extra)
    try:
        os.startfile(START / "LocalHostage.lnk")
    finally:
        os.environ.clear()
        os.environ.update(before)

    def shown() -> tuple[int, int] | None:
        for pid, name in ui.programs(APP).items():
            if name == "localhostage.exe" and (window := ui.window_of(pid)):
                return pid, window
        return None

    found = ui.wait(shown, 20)
    expect(found, "the Start menu entry opens a window")
    return found  # type: ignore[return-value]


def look_into(p: Playwright) -> Page:
    expect(ui.wait(lambda: _answers(DEBUG_PORT), 60), "the window's view is up")
    return p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}").contexts[0].pages[0]


def export(page: Page, window: int, downloads: Path) -> None:
    """Save the summary with the keyboard and Playwright detached, because it takes over the downloads while it is attached."""
    link = page.get_by_role("link", name="Download shareable summary")
    link.focus()
    page.wait_for_timeout(500)
    expect(link.evaluate("a => document.hasFocus() && a === document.activeElement"), "the export can be reached with the keyboard")
    page.context.browser.close()  # type: ignore[union-attr]
    before = set(downloads.iterdir())
    ui.press_enter(window)
    new = lambda: [f for f in set(downloads.iterdir()) - before if f.suffix == ".json"]  # noqa: E731
    expect(ui.wait(new, 20), "the shareable summary is saved in Downloads")
    expect(b'"verdict"' in new()[0].read_bytes(), f"{new()[0].name} is the summary")


def close_app(window: int) -> None:
    ui.close(window)
    left = lambda: {**ui.programs(APP), **ui.programs(r"\LocalHostage\WebView2")}  # noqa: E731
    expect(ui.wait(lambda: not left(), 15), "closing the window ends everything it started")


def says(window: int, words: str, seconds: float = 40) -> dict[int, str]:
    shown = lambda: {k: v for k, v in ui.children(window).items()}  # noqa: E731
    expect(ui.wait(lambda: any(words in t for t in shown().values()), seconds), f"the window says: {' | '.join(shown().values())}")
    return shown()


def use(p: Playwright, page: Page, window: int, local: int, live: object, downloads: Path) -> str:
    """New check, comparison, evidence, report and back, export, retest. Returns the address of the first run."""
    page.wait_for_selector("text=Run comparison", timeout=30_000)
    own = page.url
    expect(own.startswith("http://127.0.0.1:"), f"New check is in the window, from {own}")
    for name, value in (("local", f"http://localhost:{local}"), ("live", f"http://127.0.0.1:{live.server_port}"), ("path", "/search")):  # type: ignore[attr-defined]
        page.fill(f"#{name}", value)
    page.get_by_role("button", name="Run comparison").click()
    page.wait_for_selector(".verdict", timeout=120_000)
    failed = page.url
    expect(page.locator(".verdict").inner_text() == "Fail", "the comparison with the broken live page: Fail")
    export(page, window, downloads)
    page = look_into(p)
    page.get_by_role("link", name="View live console").click()
    expect("#console" in page.url and "Cannot read properties of undefined" in page.content(), "the evidence link leads to the recorded error")
    page.get_by_role("link", name="Full report").click()
    page.wait_for_url("**/report.html")
    buttons = {t: w for w, t in ui.children(window).items()}
    expect("Back" in buttons, "the full report opens in the window, with a way back")
    page.locator("img").first.scroll_into_view_if_needed()
    ui.press(buttons["Back"])
    page.wait_for_selector(".tabs")
    expect("Back" not in ui.children(window).values(), "Back returns to the run")
    live.js = GOOD  # type: ignore[attr-defined]
    page.goto(failed.replace("overview", "retest"))
    page.get_by_role("button", name="Retest").click()
    page.wait_for_url(lambda url: "/runs/" in url and failed.split("/")[4] not in url, timeout=120_000)
    expect(page.locator(".verdict").inner_text() == "Pass", "the retest after the fix: Pass")
    return failed


def main(setup: Path) -> None:
    with setup.open("rb") as f:
        print(f"{setup.name}\nsha256 {hashlib.file_digest(f, 'sha256').hexdigest()}")
    if installed() or APP.exists():
        raise SystemExit("LocalHostage is already installed here. Uninstall it first, this check would replace it.")
    expect(not ctypes.windll.shell32.IsUserAnAdmin(), "running without administrator rights")
    root = Path(tempfile.mkdtemp(prefix="LocalHostage check "))
    home = root / "My Friend"
    for folder in (r"AppData\Local\Temp", "Downloads"):
        (home / folder).mkdir(parents=True)
    windows = os.environ["SystemRoot"]
    clean = {**SETTINGS, "PATH": rf"{windows}\System32;{windows}", "USERPROFILE": str(home), "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={DEBUG_PORT}"}
    local, live = fixture(GOOD), fixture(BAD)
    try:
        other = fixture("another app", 8000)
    except OSError:
        other = None  # something has that port already, which is the same test
    window = 0
    try:
        run_setup(setup)
        expect(sorted(f.name for f in START.glob("*LocalHostage*")) == ["LocalHostage.lnk", "Save a flow (LocalHostage).lnk"], "two Start menu entries")
        with sync_playwright() as p:
            started = time.monotonic()
            pid, window = open_app(**clean)
            expect(ui.is_sharp(window), "the window draws at the scale of the screen itself")
            page = look_into(p)
            page.wait_for_selector("text=Run comparison", timeout=60_000)
            print(f"ok: New check {time.monotonic() - started:.1f} s after opening it")
            expect(":8000/" not in page.url, "port 8000 belongs to another program, so it took the next one")
            failed = use(p, page, window, local.server_port, live, home / "Downloads")
            ui.minimize(window)
            expect(open_app(**clean) == (pid, window) and ui.wait(lambda: ui.is_in_front(window), 10), "opening it again brings the same window to the front")
            names = set(ui.programs(APP).values())
            expect({"localhostage.exe", "python.exe"} <= names and not (home / r"AppData\Local\ms-playwright").exists(), f"it runs on what was installed: {', '.join(sorted(names))}")
            close_app(window)
            made = subprocess.run([APP / "LocalHostage-save-flow.exe", "--name", "trails", "--local", f"http://localhost:{local.server_port}", "--live", f"http://127.0.0.1:{live.server_port}",
                                   "--path", "/search", "--result", "#r"], env={**os.environ, **clean}, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            expect(made.returncode == 0 and (home / "LocalHostage" / "localhostage.yaml").is_file(), "Save a flow writes it where the dashboard looks")
            _, window = open_app(**clean)
            page = look_into(p)
            page.wait_for_selector("text=Run comparison", timeout=60_000)
            page.get_by_role("button", name="Run trails").click()
            page.wait_for_selector(".verdict", timeout=120_000)
            expect(page.locator(".verdict").inner_text() == "Pass", "the saved flow runs in the window: Pass")
            page.locator(".dash-nav").get_by_role("link", name="History").click()
            expect(failed.split("/")[4] in page.content() and "My Friend" in page.content(), "after a restart the history still has the first run")
            close_app(window)
        window = broken(clean, root)
        run_setup(setup)
        expect(len(list((home / "LocalHostage" / "runs").glob("*/report.json"))) == 3, "installing again keeps the three runs")
        CACHE.mkdir(parents=True, exist_ok=True)  # the one of the real user, the windows above had theirs in the new folder
        (CACHE / "left.txt").write_text("cache")
        uninstall()
        expect(not CACHE.exists() and not list(START.glob("*LocalHostage*")), "no cache and no Start menu entry left")
        expect(len(list((home / "LocalHostage" / "runs").glob("*/report.json"))) == 3 and (home / "LocalHostage" / "localhostage.yaml").is_file(), "the runs and the saved flow are still there")
        expect(_answers(8000), "the other program on port 8000 is still running")
        print("ALL OK")
    finally:
        if window:
            ui.close(window)
            ui.wait(lambda: not ui.programs(APP), 15)
        if installed():
            uninstall()
        if other:
            other.shutdown()
        shutil.rmtree(root, ignore_errors=True)


def broken(clean: dict[str, str], root: Path) -> int:
    """No WebView2, no browser for the comparisons, no Python: each is said in the window, with something to do."""
    empty = root / "no webview"
    empty.mkdir()
    _, window = open_app(**clean, WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=str(empty))
    choices = {t: w for w, t in says(window, "Microsoft Edge WebView2, which is not on this PC").items()}
    expect({"Get WebView2 from Microsoft", "Try again", "Use my browser"} <= set(choices), "with a way to get it and a way around it")
    ui.press(choices["Use my browser"])
    says(window, "LocalHostage is open in your browser")
    expect(ui.wait(lambda: ui.titled("New check - LocalHostage"), 20), f"Use my browser opens it there: {ui.titled('New check - LocalHostage')}")
    close_app(window)
    for path, words in ((next(APP.glob("browsers/*/*/chrome-headless-shell.exe")), "Install LocalHostage again"), (APP / "runtime" / "python.exe", "files are missing")):
        path.rename(path.with_suffix(".gone"))
        _, window = open_app(**clean)
        says(window, words)
        close_app(window)
        path.with_suffix(".gone").rename(path)
    return 0


def _answers(port: int) -> bool:
    import socket
    try:
        socket.create_connection(("127.0.0.1", port), 0.5).close()
        return True
    except OSError:
        return False


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
