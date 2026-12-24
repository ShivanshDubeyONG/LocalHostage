"""Build the portable Windows package.

    venv\\Scripts\\python packaging\\windows\\build.py

Run it on Windows x64 from a clean checkout. It writes dist\\LocalHostage-<version>-windows-x64.zip and its .sha256.
Python and the packages are pinned by checksum here and in requirements.txt, the browser is the one the pinned Playwright
downloads for itself. The launcher is compiled with the C# compiler of the .NET Framework that Windows ships.
"""
from __future__ import annotations

import getpass
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
WORK, DIST = REPO / "build" / "windows", REPO / "dist"
CACHE, STAGE = WORK / "cache", WORK / "LocalHostage"
PYTHON = ("https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip", "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b")
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / r"Microsoft.NET\Framework64\v4.0.30319\csc.exe"
ZIP_DATE = (2026, 1, 1, 0, 0, 0)  # the same for every file, so the ZIP does not say when it was built
LONGEST = 150  # characters in a path inside the ZIP; Explorer stops extracting at 260 in all


def version() -> str:
    return re.search(r'"(.+)"', (REPO / "src/localhostage/__init__.py").read_text(encoding="utf-8"))[1]


def run(*command: object, **env: str) -> None:
    subprocess.run([str(c) for c in command], check=True, env={**os.environ, **env}, stdout=subprocess.DEVNULL)


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url: str, expected: str) -> Path:
    """A file from the cache, downloaded the first time. Its checksum is checked every time."""
    file = CACHE / url.rsplit("/", 1)[1]
    if not file.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, file)
    if sha256(file) != expected:
        raise SystemExit(f"error: {file} does not have the expected checksum. Delete it and run this again.")
    return file


def write_checksum(file: Path) -> None:
    file.with_name(file.name + ".sha256").write_text(f"{sha256(file)}  {file.name}\n", encoding="ascii", newline="\n")


def add_python() -> None:
    with zipfile.ZipFile(fetch(*PYTHON)) as z:
        z.extractall(STAGE / "runtime")
    # this file is all the bundled Python looks at: no registry, no PYTHONPATH, no user packages
    next((STAGE / "runtime").glob("python*._pth")).write_text("python311.zip\n.\n../app\n", encoding="ascii")


def add_packages() -> None:
    app, pip = STAGE / "app", (sys.executable, "-m", "pip", "--disable-pip-version-check")
    target = ("--target", app, "--no-compile", "--only-binary", ":all:", "--platform", "win_amd64", "--python-version", "3.11")
    run(*pip, "install", *target, "--no-deps", "--require-hashes", "-r", HERE / "requirements.txt")
    wheels = WORK / "wheel"
    shutil.rmtree(wheels, ignore_errors=True)
    run(*pip, "wheel", REPO, "--no-deps", "--wheel-dir", wheels)
    run(*pip, "install", *target, "--no-deps", *wheels.glob("localhostage-*.whl"))
    shutil.rmtree(app / "bin", ignore_errors=True)  # launchers that hold the path of the Python that built this
    for file in [*app.glob("*.dist-info/direct_url.json"), *app.glob("*.dist-info/RECORD")]:
        file.unlink()


def add_browser() -> None:
    browsers = STAGE / "browsers"
    node = STAGE / "app/playwright/driver"
    run(node / "node.exe", node / "package/cli.js", "install", "chromium", "--only-shell", PLAYWRIGHT_BROWSERS_PATH=str(browsers))
    for extra in (browsers / ".links", *browsers.glob("ffmpeg-*")):  # paths of this machine, and a video encoder nothing here uses
        shutil.rmtree(extra, ignore_errors=True)


def compile_cs(to: Path, sources: list[Path], *options: str) -> None:
    folder = WORK / "source"
    folder.mkdir(parents=True, exist_ok=True)
    ready = [folder / source.name for source in sources]
    for source, copy in zip(sources, ready):
        copy.write_text(source.read_text(encoding="utf-8").replace("@VERSION@", version()), encoding="utf-8")
    run(CSC, "/nologo", "/optimize", "/platform:x64", f"/win32icon:{HERE / 'LocalHostage.ico'}", f"/out:{to}", *options, *ready)


def add_launcher() -> None:
    compile_cs(STAGE / "LocalHostage.exe", [HERE / "Bundle.cs", HERE / "LocalHostage.cs"])
    for file, name in ((HERE / "Save a flow.cmd", "Save a flow.cmd"), (REPO / "LICENSE", "LICENSE.txt"), (HERE / "README.txt", "README.txt")):
        (STAGE / name).write_text(file.read_text(encoding="utf-8").replace("@VERSION@", version()), encoding="utf-8", newline="\r\n")


def compile_python() -> None:
    """Bytecode made by the bundled Python, with paths relative to the package, so the first start is not the slow one."""
    run(STAGE / "runtime/python.exe", "-m", "compileall", "-q", "-s", STAGE, "--invalidation-mode", "unchecked-hash", STAGE / "app")


def problems(folder: Path, *public: str) -> list[str]:
    """What must not ship: anything that names this machine, and a path Explorer could not extract.

    public: words that may contain the name of the user, like the package name that the Store gave out."""
    names = {getpass.getuser(), platform.node(), str(REPO), REPO.as_posix()} - {""}
    needles = {n.lower().encode(kind) for n in names for kind in ("utf-8", "utf-16-le")}
    # the author's name belongs in the license, the footer and the launcher's properties
    author = [a.encode(kind) for a in ("shivanshdubeyong", "shivansh dubey", *(p.lower() for p in public)) for kind in ("utf-8", "utf-16-le")]
    found = []
    for file in (f for f in folder.rglob("*") if f.is_file()):
        inside = file.relative_to(folder.parent).as_posix()
        if len(inside) > LONGEST:
            found.append(f"{inside} is longer than {LONGEST} characters")
        data = file.read_bytes().lower()
        for word in author:
            data = data.replace(word, b"")
        found += [f"{inside} holds {n!r}" for n in needles if n in data]
        if file.name in ("run.json", "report.json", "replay.json") or file.suffix in (".log", ".env"):
            found.append(f"{inside} is run data or a log")
    return found


def pack() -> Path:
    DIST.mkdir(exist_ok=True)
    target = DIST / f"LocalHostage-{version()}-windows-x64.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for file in sorted(f for f in STAGE.rglob("*") if f.is_file()):
            info = zipfile.ZipInfo(file.relative_to(STAGE.parent).as_posix(), ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, file.read_bytes())
    write_checksum(target)
    return target


def stage() -> None:
    """Put the files together that the ZIP and the installer share."""
    if sys.platform != "win32" or platform.machine() != "AMD64" or not CSC.is_file():
        raise SystemExit("error: this builds on Windows x64 with the .NET Framework 4 it ships.")
    shutil.rmtree(STAGE, ignore_errors=True)
    for step in (add_python, add_packages, add_browser, add_launcher, compile_python):
        print(f"{step.__name__}...", flush=True)
        step()


def main() -> None:
    stage()
    if found := problems(STAGE):
        raise SystemExit("error: not packed:\n" + "\n".join(found[:20]))
    target = pack()
    print(f"{target}\n{target.stat().st_size / 1e6:.0f} MB, sha256 {sha256(target)}")


if __name__ == "__main__":
    main()
