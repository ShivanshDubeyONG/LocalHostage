"""Build the public showcase: static pages of the two recorded runs, drawn with the dashboard's own templates.

    python showcase/build.py        writes showcase/dist

Needs no browser and no server. Every link becomes a relative one to a file that is really written, so the folder works
on any static host and opened from disk. The build stops if a page holds anything a public page must not.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import ChoiceLoader, Environment, FileSystemLoader

from localhostage.dashboard.run_view import TABS, run_context
from localhostage.report_html import PACKAGE_DIR, load_side, page_css
from localhostage.runs import load_report

HERE = Path(__file__).resolve().parent
RECORDED, DIST = HERE / "recorded", HERE / "dist"
SLUGS = [("crash", "Before the fix"), ("fixed", "After the fix")]  # in the order they ran
SOURCE = "https://github.com/ShivanshDubeyONG/LocalHostage"
GUIDE = "/save-a-flow"
# the only addresses a page may name: the two recorded sides, the source, and the namespace of inline SVG
HOSTS = {"localhost:5173", "trail-finder.example", "your-app.example.com", "github.com", "www.w3.org"}
MACHINE = [r"\b[A-Za-z]:[\\/](?!/)", r"/(?:home|Users|tmp|mnt)/", r"127\.0\.0\.1", r"\bonrender\.com", r"\b(?:replay|report|retest|run)\.json", r"report\.html"]


@dataclass
class Download:
    """A published file for Windows. Publish the release first, then change this: the page links straight to the file."""
    version: str
    size: str
    sha256: str
    publisher: str = ""  # who signed it. Only the installer has one, the portable ZIP is not signed

    @property
    def kind(self) -> str:
        return "installer" if self.publisher else "ZIP"

    @property
    def file(self) -> str:
        return f"LocalHostage-{self.version}-windows-x64{'-setup.exe' if self.publisher else '.zip'}"

    @property
    def url(self) -> str:
        return f"{SOURCE}/releases/download/v{self.version}/{self.file}"


DOWNLOAD = Download("0.1.0", "204 MB", "17ef6fea25278b74bcca2d3aae68e84c2430c37adba92401c131f51a8305eb3c")
# The installer takes the place of the ZIP once this names one, and the ZIP becomes the second choice. Only a published file that
# build_installer.py found signed and timestamped belongs here: Download("0.2.0", "147 MB", "<sha256>", "<publisher in the certificate>")
INSTALLER: Download | None = None


class BuildError(Exception):
    pass


def page_problems(html: str) -> list[str]:
    """What must not be in a public page: a script or form, an address that is not on the list, a path of a machine."""
    found = [f"has {tag}" for tag in ("<script", "<form", 'http-equiv="refresh"') if tag in html]
    hosts = {urlsplit(url).netloc for url in re.findall(r"https?://[^\s\"'<>)&]+", html)}
    found += [f"names the address {host}" for host in sorted(hosts - HOSTS)]
    return found + [f"holds {m[0]!r}" for pattern in MACHINE for m in [re.search(pattern, html)] if m]


class Site:
    """The recorded runs and where their pages go: crash/overview.html, fixed/retest.html and so on."""

    def __init__(self, recorded: Path, out: Path, installer: Download | None = INSTALLER) -> None:
        self.out, self.installer = out, installer
        self.dirs = sorted(d for d in recorded.iterdir() if d.is_dir()) if recorded.is_dir() else []
        if len(self.dirs) != len(SLUGS):
            raise BuildError(f"{recorded} should hold {len(SLUGS)} runs, found {len(self.dirs)}. Run: python showcase/record.py")
        self.slug = {d.name: slug for d, (slug, _) in zip(self.dirs, SLUGS)}
        self.env = Environment(loader=ChoiceLoader([FileSystemLoader(HERE / "templates"), FileSystemLoader(PACKAGE_DIR / "templates")]), autoescape=True)
        self.css = page_css("dashboard")

    def _link(self, target: str, run: str) -> str:
        """The address of one link as seen from the pages of a run, or from the front page when run is ''."""
        if target.startswith(("#", "data:")) or target in (SOURCE, DOWNLOAD.url, self.installer and self.installer.url):
            return target
        up, (path, mark, part) = "../" if run else "", target.partition("#")
        if path == "/":
            return f"{up}index.html{mark}{part}"
        if path == GUIDE:
            return f"{up}save-a-flow.html"
        parts = [p for p in path.split("/") if p]
        if path in dict(TABS):  # written as steps#step-default-live-3 on a run's own pages
            return f"{path}.html{mark}{part}"
        if path.startswith("/runs/") and len(parts) > 2 and parts[1] in self.slug:
            folder = "" if parts[1] == run else f"{up}{self.slug[parts[1]]}/"
            if len(parts) == 3 and parts[2] in dict(TABS):
                return f"{folder}{parts[2]}.html{mark}{part}"
            if path.endswith(".png"):
                return folder + self._screenshot(parts[1], parts[2:])
        raise BuildError(f"no public page for the link {target!r}")

    def _screenshot(self, run: str, parts: list[str]) -> str:
        source = next(d for d in self.dirs if d.name == run).joinpath(*parts)
        name = "-".join(parts[-2:])  # live-failure.png; there is one variant
        shutil.copyfile(source, self.out / self.slug[run] / name)
        return name

    def _sheet(self, *names: str) -> str:
        css = "\n".join([self.css, *((PACKAGE_DIR / "static" / name).read_text(encoding="utf-8") for name in names), (HERE / "showcase.css").read_text(encoding="utf-8")])
        return re.sub(r"/\*.*?\*/\s*", "", css, flags=re.S)  # the comments are for whoever edits the sheets

    def _write(self, to: str, template: str, sheets: tuple[str, ...] = (), run: str = "", **context: Any) -> None:
        html = self.env.get_template(template).render(css=self._sheet(*sheets), **context)
        html = re.sub(r'\b(href|src)="([^"]*)"', lambda m: f'{m[1]}="{self._link(m[2], run)}"', html)
        if problems := page_problems(html):
            raise BuildError(f"{to} is not fit to publish: it {', '.join(problems)}")
        (self.out / to).write_text(html, encoding="utf-8", newline="\n")

    def _front(self) -> None:
        self._check_story()
        crash, fixed = (d.name for d in self.dirs)
        self._write("index.html", "home.html.j2", crash=crash, fixed=fixed, sides=self._sides(), download=self.installer or DOWNLOAD, portable=DOWNLOAD)
        self._write("save-a-flow.html", "save-a-flow.html.j2", installed=bool(self.installer))

    def _sides(self) -> list[dict[str, Any]]:
        """Both sides of the failing run as recorded: address, status and the screenshot after the search."""
        told = [("local", "final", "pass", "Search worked", "The search page on localhost lists three trails for Highlands."),
                ("live", "failure", "fail", "Search crashed", "The same search on the live site. Highlands is typed in and no trails are listed.")]
        sides = []
        for side, shot, verdict, says, alt in told:
            step = load_side(self.dirs[0], "default", side).steps[0]
            sides.append({"side": side, "address": step.final_url.split("//")[1], "status": step.status, "verdict": verdict, "says": says,
                          "shot": f"/runs/{self.dirs[0].name}/default/{side}/{shot}.png", "alt": alt})
        return sides

    def _check_story(self) -> None:
        """The front page tells the recording in words of its own, so stop when a new recording says something else."""
        for run_dir, verdict, live_errors in zip(self.dirs, ("fail", "pass"), (True, False)):
            local, live = (load_side(run_dir, "default", side) for side in ("local", "live"))
            told = local and live and [s.steps[0].status for s in (local, live)] == [200, 200] and not local.page_errors
            if not told or bool(live.page_errors) != live_errors or load_report(run_dir)["verdict"] != verdict:
                raise BuildError(f"the front page does not describe what {run_dir.name} recorded. Change showcase/templates/home.html.j2 or run: python showcase/record.py")

    def build(self) -> list[Path]:
        if self.out.exists():
            shutil.rmtree(self.out)
        recorded = [(d.name, label) for d, (_, label) in zip(self.dirs, SLUGS)]
        for run_dir, (slug, label) in zip(self.dirs, SLUGS):
            (self.out / slug).mkdir(parents=True)
            for tab, _ in TABS:
                context = run_context(load_report(run_dir), run_dir, tab)
                after_fix = "" if run_dir == self.dirs[-1] else f"/runs/{self.dirs[-1].name}/retest"
                self._write(f"{slug}/{tab}.html", "run.html.j2", ("run.css",), run_dir.name, recorded=recorded, after_fix=after_fix, this_run=label, evidence_name="Evidence", **context)
        self._front()
        return sorted(p for p in self.out.rglob("*") if p.is_file())


if __name__ == "__main__":
    try:
        written = Site(RECORDED, DIST).build()
    except BuildError as e:
        raise SystemExit(f"error: {e}")
    print(f"{len(written)} files in {DIST}")
