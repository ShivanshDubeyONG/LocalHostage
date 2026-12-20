"""Smoke test of an installed LocalHostage wheel, using only the built-in demo apps.

Run it with the python of the venv the wheel was installed into, from a folder outside
the checkout, with -I so the checkout can never end up on sys.path:

    <venv python> -I smoke_installed.py <empty runs folder>
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import sysconfig
from importlib import resources
from pathlib import Path

ASSETS = [
    "templates/report.html.j2", "templates/index.html.j2", "templates/_brand.html.j2", "templates/_scope.html.j2",
    "templates/dash/base.html.j2", "templates/dash/run.html.j2", "templates/dash/home.html.j2",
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
    print("PASS")


if __name__ == "__main__":
    main()
