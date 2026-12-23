"""Build the public showcase: static pages of the two recorded runs, drawn with the dashboard's own templates.

    python showcase/build.py        writes showcase/dist

Needs no browser and no server. Every link becomes a relative one to a file that is really written, so the folder works
on any static host and opened from disk. The build stops if a page holds anything a public page must not.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import ChoiceLoader, Environment, FileSystemLoader

from localhostage.dashboard.pages import split_runs
from localhostage.dashboard.run_view import TABS, run_context
from localhostage.report_html import PACKAGE_DIR, load_side, page_css
from localhostage.runs import load_report

HERE = Path(__file__).resolve().parent
RECORDED, DIST = HERE / "recorded", HERE / "dist"
SLUGS = [("crash", "Before the fix"), ("fixed", "After the fix")]  # in the order they ran
SOURCE = "https://github.com/ShivanshDubeyONG/LocalHostage"
# the only addresses a page may name: the two recorded sides, the source, and the namespace of inline SVG
HOSTS = {"localhost:5173", "trail-finder.example", "github.com", "www.w3.org"}
MACHINE = [r"\b[A-Za-z]:[\\/](?!/)", r"/(?:home|Users|tmp|mnt)/", r"127\.0\.0\.1", r"\bonrender\.com", r"\b(?:replay|report|retest|run)\.json", r"report\.html"]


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

    def __init__(self, recorded: Path, out: Path) -> None:
        self.out = out
        self.dirs = sorted(d for d in recorded.iterdir() if d.is_dir()) if recorded.is_dir() else []
        if len(self.dirs) != len(SLUGS):
            raise BuildError(f"{recorded} should hold {len(SLUGS)} runs, found {len(self.dirs)}. Run: python showcase/record.py")
        self.slug = {d.name: slug for d, (slug, _) in zip(self.dirs, SLUGS)}
        self.env = Environment(loader=ChoiceLoader([FileSystemLoader(HERE / "templates"), FileSystemLoader(PACKAGE_DIR / "templates")]), autoescape=True)
        self.css = page_css("dashboard")

    def _link(self, target: str, run: str) -> str:
        """The address of one link as seen from the pages of a run, or from the front page when run is ''."""
        if target.startswith(("#", "data:")) or target == SOURCE:
            return target
        up, (path, mark, part) = "../" if run else "", target.partition("#")
        if path == "/":
            return f"{up}index.html"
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

    def _sheet(self, name: str) -> str:
        css = "\n".join([self.css, (PACKAGE_DIR / "static" / name).read_text(encoding="utf-8"), (HERE / "showcase.css").read_text(encoding="utf-8")])
        return re.sub(r"/\*.*?\*/\s*", "", css, flags=re.S)  # the comments are for whoever edits the sheets

    def _write(self, to: str, template: str, sheet: str, run: str = "", **context: Any) -> None:
        html = self.env.get_template(template).render(css=self._sheet(sheet), **context)
        html = re.sub(r'\b(href|src)="([^"]*)"', lambda m: f'{m[1]}="{self._link(m[2], run)}"', html)
        if problems := page_problems(html):
            raise BuildError(f"{to} is not fit to publish: it {', '.join(problems)}")
        (self.out / to).write_text(html, encoding="utf-8", newline="\n")

    def _front(self) -> None:
        rows, _ = split_runs(self.dirs[0].parent)
        by_name = {r["name"]: r for r in rows}
        runs = [{**by_name[d.name], "title": label, "context": f"{by_name[d.name]['title']} · {by_name[d.name]['context']}", "short_day": by_name[d.name]["day"]} for d, (_, label) in zip(self.dirs, SLUGS)]
        self._write("index.html", "home.html.j2", "workbench.css", runs=runs, checked=rows[0]["title"], sides=[(side, self._says(side)) for side in ("local", "live")])

    def _says(self, side: str) -> str:
        """'HTTP 200, JavaScript error' for one side of the first run."""
        run = load_side(self.dirs[0], "default", side)
        if run is None:
            raise BuildError(f"the recorded {side} side of {self.dirs[0].name} cannot be read. Run: python showcase/record.py")
        return f"HTTP {run.steps[0].status}, {'JavaScript error' if run.page_errors else 'no errors'}"

    def build(self) -> list[Path]:
        if self.out.exists():
            shutil.rmtree(self.out)
        recorded = [(d.name, label) for d, (_, label) in zip(self.dirs, SLUGS)]
        for run_dir, (slug, label) in zip(self.dirs, SLUGS):
            (self.out / slug).mkdir(parents=True)
            for tab, _ in TABS:
                context = run_context(load_report(run_dir), run_dir, tab)
                self._write(f"{slug}/{tab}.html", "run.html.j2", "run.css", run_dir.name, recorded=recorded, this_run=label, evidence_name="Evidence", **context)
        self._front()
        return sorted(p for p in self.out.rglob("*") if p.is_file())


if __name__ == "__main__":
    try:
        written = Site(RECORDED, DIST).build()
    except BuildError as e:
        raise SystemExit(f"error: {e}")
    print(f"{len(written)} files in {DIST}")
