"""Render the dashboard pages. Page data comes from the runs folder and the folder serve was started in."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from localhostage import __version__
from localhostage.config import ConfigError, load_config
from localhostage.demo import BROKEN, NONE
from localhostage.export_cmd import VERDICTS
from localhostage.index_html import build_rows
from localhostage.report_html import PACKAGE_DIR, page_css
from localhostage.runs import RUN_NAME

# autoescape=True on purpose, as for the report: ".html.j2" would not match select_autoescape
_ENV = Environment(loader=FileSystemLoader(PACKAGE_DIR / "templates"), autoescape=True)

DEMO_NOTES = {
    NONE: "Both sides are the working app. Expect no findings.",
    "wrong_host": "The live frontend calls another API host.",
    "localhost_baked": "The live bundle still contains a localhost URL.",
    "same_answer": "The live app gives the same answer to every question.",
    "cors_missing": "The live API does not allow the page's origin (CORS).",
    "http_500": "The live API returns HTTP 500.",
    "undefined_url": "The live frontend requests a URL with 'undefined' in it.",
}


@dataclass
class SavedFlow:
    index: int
    file: str
    local_url: str = ""
    live_url: str = ""
    flow: str = ""
    error: str = ""


def find_saved_flows(folder: Path) -> list[SavedFlow]:
    """Config files next to where serve was started: localhostage.yaml and localhostage.<name>.yaml."""
    found = []
    for i, path in enumerate(sorted(folder.glob("localhostage*.yaml"))):
        try:
            cfg = load_config(path)
            found.append(SavedFlow(i, path.name, cfg.local_url, cfg.live_url, cfg.flow))
        except ConfigError as e:
            found.append(SavedFlow(i, path.name, error=str(e)))
    return found


def split_runs(out_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(project runs, demo runs), newest first.

    Only folders that hold a run: named like one, with a readable report.json and a verdict. Anything else in the
    runs folder (screenshots, a half-written run) is left on disk and not listed.
    """
    rows = [r for r in build_rows(out_dir) if RUN_NAME.fullmatch(r["name"]) and r["readable"] and r["verdict"] in VERDICTS]
    return [r for r in rows if not r.get("demo")], [r for r in rows if r.get("demo")]


def demo_choices() -> list[dict[str, str]]:
    return [{"name": n, "note": DEMO_NOTES.get(n, ""), "check": BROKEN.get(n, "")} for n in [NONE, *BROKEN]]


# extra styles per page; the form and the page that waits for its result share one layout
SHEETS = {"home": "workbench.css", "job": "workbench.css", "run": "run.css"}


def render(template: str, **context: Any) -> str:
    css = page_css("dashboard")
    if template in SHEETS:
        css += "\n" + (PACKAGE_DIR / "static" / SHEETS[template]).read_text(encoding="utf-8")
    return _ENV.get_template(f"dash/{template}.html.j2").render(css=css, version=__version__, **context)
