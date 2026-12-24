"""Take the three screenshots of "Your first check" from a built Windows ZIP, used the way a new user does.

    python showcase/first_check.py dist/LocalHostage-<version>-windows-x64.zip

The ZIP is extracted for an empty user profile and LocalHostage.exe is started. Local and live are the fixture of
record.py. The one thing added to the extracted copy is where trail-finder.example leads, since that site is made up.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "packaging" / "windows")]

from check import Friend, close  # noqa: E402
from showcase.record import LIVE_HOST, LOCAL_PORT, trail_app  # noqa: E402

SHOTS = HERE / "first-check"
WINDOW = {"width": 880, "height": 600}
ROUTE = "/highlands"


def lead_to_fixture(app: Path, port: int) -> None:
    """Give the bundled Python the made-up address: `import site` in its path file, and a sitecustomize that sets it."""
    paths = next((app / "runtime").glob("python*._pth"))
    paths.write_text(paths.read_text(encoding="ascii") + "import site\n", encoding="ascii")
    (app / "app" / "sitecustomize.py").write_text(
        f"import sys\nsys.path.append({str(HERE.parent)!r})\nfrom showcase.record import live_name\nopened = live_name({port})\nopened.__enter__()\n", encoding="utf-8")


def shoot(page: Page, name: str, **options: object) -> None:
    page.screenshot(path=str(SHOTS / f"{name}.jpg"), type="jpeg", quality=86, **options)  # type: ignore[arg-type]


def main(archive: Path) -> None:
    SHOTS.mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="LocalHostage shots "))
    friend = Friend(archive, root)
    try:
        with trail_app(LOCAL_PORT, True), trail_app(0, False) as live, sync_playwright() as p:
            lead_to_fixture(friend.app, live.server_port)
            _, url = friend.launch()
            page = p.chromium.launch().new_page(viewport=WINDOW, device_scale_factor=1.5, reduced_motion="reduce")
            page.goto(url)
            shoot(page, "open")
            for field, value in (("local", f"http://localhost:{LOCAL_PORT}"), ("live", f"http://{LIVE_HOST}"), ("path", ROUTE)):
                page.fill(f"#{field}", value)
            shoot(page, "enter", clip={"x": 0, "y": 306, "width": 880, "height": 236})
            page.get_by_role("button", name="Run comparison").click()
            page.wait_for_selector(".verdict", timeout=120_000)
            if page.locator(".verdict").inner_text() != "Fail":
                raise SystemExit("error: the comparison did not fail as the walkthrough says")
            shoot(page, "read")
            print(page.locator("main").inner_text()[:600])
    finally:
        for process in friend.started:
            if process.poll() is None:
                close(process)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
