"""Build the package for the Microsoft Store: the files of the installer, as an MSIX.

    venv\\Scripts\\python packaging\\windows\\build_msix.py [--keep-stage]
        writes dist\\LocalHostage-<version>-windows-x64-dev.msix, with a made-up identity. For testing only.

    venv\\Scripts\\python packaging\\windows\\build_msix.py --name <..> --publisher <CN=..> --publisher-name <..>
        writes dist\\LocalHostage-<version>-windows-x64-store.msix, to upload in Partner Center.
        The three values are under Product management, Product identity: Package/Identity/Name,
        Package/Identity/Publisher and Package/Properties/PublisherDisplayName.

Neither is signed. The Store signs what it publishes. store\\install-dev.ps1 signs and installs the test package, on a
throwaway Windows only.
The packaging tools are Microsoft's, pinned by checksum. Nothing is installed.
"""
from __future__ import annotations

import argparse
import html
import re
import shutil
import zipfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

import build
import build_installer

SDK = ("https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.buildtools/10.0.28000.3231/microsoft.windows.sdk.buildtools.10.0.28000.3231.nupkg", "8a4264ae5b6294fbe74718f954fe276a5ee88c0df2b2483a6e5f53ce2be963d0")
LAYOUT = build.WORK / "msix"
STORE = build.HERE / "store"
DEV = ("LocalHostage.Development", "CN=LocalHostage Development", "LocalHostage Development")
LEFT_OUT = {"LocalHostage.exe", "README.txt", "Save a flow.cmd"}  # of the ZIP; the window app has its own LocalHostage.exe
LOGOS = {"StoreLogo": (50, 50), "Square44x44Logo": (44, 44), "Square150x150Logo": (150, 150), "Wide310x150Logo": (310, 150)}
ON_TASKBAR = (16, 20, 24, 32, 48, 64, 256)


def package_version(version: str) -> str:
    """0.2.0 becomes 1.2.0.0: the Store refuses a first part of 0 and keeps the fourth for itself."""
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major + 1}.{minor}.{patch}.0"


def tools() -> Path:
    folder = build.CACHE / "sdk"
    if not (folder / "makeappx.exe").is_file():
        with zipfile.ZipFile(build.fetch(*SDK)) as z:
            for name in (n for n in z.namelist() if n.startswith("bin/") and "/x64/" in n and n.count("/") == 3):
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name.rsplit("/", 1)[1]).write_bytes(z.read(name))
    return folder


def manifest(name: str, publisher: str, publisher_name: str) -> str:
    text = (STORE / "AppxManifest.xml").read_text(encoding="utf-8")
    values = {"NAME": name, "PUBLISHER": publisher, "PUBLISHER_NAME": publisher_name, "PACKAGE_VERSION": package_version(build.version())}
    for key, value in values.items():
        text = text.replace(f"@{key}@", html.escape(value))
    return text


def look(name: str) -> str:
    """altform-unplated is for dark taskbars, altform-lightunplated for light ones."""
    return "tile" if "scale" in name else "dark" if name.endswith("altform-unplated") else "light"


def draw_logos(to: Path) -> None:
    """The mark of the dashboard in every size Windows asks for, with nothing behind it."""
    to.mkdir()
    sizes = {f"{name}.scale-{scale}": (w * scale // 100, h * scale // 100) for name, (w, h) in LOGOS.items() for scale in (100, 200)}
    for size in ON_TASKBAR:
        sizes |= {f"Square44x44Logo.targetsize-{size}{form}": (size, size) for form in ("", "_altform-unplated", "_altform-lightunplated")}
    templates = Environment(loader=FileSystemLoader(build.REPO / "src/localhostage/templates"), autoescape=True)
    mark = templates.get_template("_brand.html.j2").module.mark()  # type: ignore[attr-defined]
    css = (STORE / "logo.css").read_text(encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (w, h) in sizes.items():
            page = browser.new_page(viewport={"width": w, "height": h})
            page.set_content(f"<style>{css}</style><body class='{look(name)}'>{mark}")
            page.screenshot(path=str(to / f"{name}.png"), omit_background=True)
            page.close()
        browser.close()


def lay_out(identity: tuple[str, str, str]) -> None:
    shutil.rmtree(LAYOUT, ignore_errors=True)
    LAYOUT.mkdir(parents=True)
    (LAYOUT / "AppxManifest.xml").write_text(manifest(*identity), encoding="utf-8", newline="\n")
    draw_logos(LAYOUT / "Assets")
    index_logos()  # before the rest is there, it takes folder names of the packages for languages
    shutil.copytree(build.STAGE, LAYOUT, dirs_exist_ok=True, ignore=lambda folder, names: LEFT_OUT if Path(folder) == build.STAGE else set())
    shutil.copytree(build_installer.PROGRAM, LAYOUT, dirs_exist_ok=True)


def index_logos() -> None:
    """resources.pri, which tells Windows which logo is for which size."""
    config, makepri = build.WORK / "priconfig.xml", tools() / "makepri.exe"
    build.run(makepri, "createconfig", "/cf", config, "/dq", "en-US", "/o")
    whole = re.sub(r"<packaging>.*?</packaging>", "", config.read_text(encoding="utf-8"), flags=re.S)  # one index, not one per scale
    config.write_text(whole, encoding="utf-8")
    build.run(makepri, "new", "/pr", LAYOUT, "/cf", config, "/mn", LAYOUT / "AppxManifest.xml", "/of", LAYOUT / "resources.pri", "/o")


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--keep-stage", action="store_true", help="use the files the last build put together")
    for field in ("--name", "--publisher", "--publisher-name"):
        ask.add_argument(field)
    args = ask.parse_args()
    given = (args.name, args.publisher, args.publisher_name)
    if any(given) and not all(given):
        ask.error("the Store package needs all three: --name, --publisher and --publisher-name")
    if not args.keep_stage:
        build.stage()
    print("add_program...", flush=True)
    build_installer.add_program()
    print("lay_out...", flush=True)
    identity = given if all(given) else DEV
    lay_out(identity)
    if found := build.problems(LAYOUT, identity[0]):
        raise SystemExit("error: not packed:\n" + "\n".join(found[:20]))
    package = build.DIST / f"LocalHostage-{build.version()}-windows-x64-{'store' if all(given) else 'dev'}.msix"
    print("makeappx...", flush=True)
    build.DIST.mkdir(exist_ok=True)
    build.run(tools() / "makeappx.exe", "pack", "/o", "/h", "SHA256", "/d", LAYOUT, "/p", package)
    build.write_checksum(package)
    print(f"{package}\n{package.stat().st_size / 1e6:.0f} MB, version {package_version(build.version())}, sha256 {build.sha256(package)}")


if __name__ == "__main__":
    main()
