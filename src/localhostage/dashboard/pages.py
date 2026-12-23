"""Render the dashboard pages. Page data comes from the runs folder and the folder serve was started in."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from localhostage import __version__
from localhostage.dashboard.check_form import recorded_check
from localhostage.demo import BROKEN
from localhostage.demo_catalog import DEMOS
from localhostage.export_cmd import VERDICTS
from localhostage.index_html import build_rows
from localhostage.report_html import PACKAGE_DIR, page_css
from localhostage.runs import RUN_NAME, load_report

# autoescape=True on purpose, as for the report: ".html.j2" would not match select_autoescape
_ENV = Environment(loader=FileSystemLoader(PACKAGE_DIR / "templates"), autoescape=True)


def split_runs(out_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(project runs, demo runs), newest first.

    Only folders that hold a run: named like one, with a readable report.json and a verdict. Anything else in the
    runs folder (screenshots, a half-written run) is left on disk and not listed.
    """
    rows = [r for r in build_rows(out_dir) if RUN_NAME.fullmatch(r["name"]) and r["readable"] and r["verdict"] in VERDICTS]
    for r in rows:
        r["reusable"] = r["kind"] == "route" and recorded_check(load_report(out_dir / r["name"])) is not None
    return tell_apart([r for r in rows if r["kind"] != "demo"]), tell_apart([r for r in rows if r["kind"] == "demo"])


def tell_apart(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows that would read the same get their seconds, and the end of their run id if that is not enough."""
    def alike(rows: list[dict[str, Any]]) -> list[bool]:
        keys = [(r["title"], r["context"], r["day"], r["clock"]) for r in rows]
        seen = Counter(keys)
        return [seen[key] > 1 for key in keys]

    def seconds(r: dict[str, Any]) -> str:
        return datetime.fromisoformat(r["created"]).strftime("%H:%M:%S") if r["clock"] else ""

    rows = [{**r, "clock": seconds(r)} if twin else r for r, twin in zip(rows, alike(rows))]
    # two runs in one second are 20261223-030053 and 20261223-030053-2
    return [{**r, "clock": f"{r['clock']} #{r['name'][16:] or 1}".strip()} if twin else r for r, twin in zip(rows, alike(rows))]


def short_days(rows: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """'22 Dec' for lists that are not grouped by day, with the year only when it is not this one."""
    return [{**r, "short_day": r["day"].removesuffix(f" {today.year}")} for r in rows]


def by_day(rows: list[dict[str, Any]], today: date) -> list[tuple[tuple[str, str], list[dict[str, Any]]]]:
    """[(("22 Dec", ""), rows), (("3 Jan", "2025"), rows)]: the year is small print, and left out when it is this one."""
    def split(day: str) -> tuple[str, str]:
        name, _, year = day.rpartition(" ")
        return (name, "" if year == str(today.year) else year) if name else (day, "")
    return [(split(day), list(group)) for day, group in groupby(rows, key=lambda r: r["day"])]


def demo_choices() -> list[dict[str, str]]:
    return [{"name": n, "title": title, "note": note, "check": BROKEN.get(n, "")} for n, (title, note) in DEMOS.items()]


# extra styles per page; the form and the page that waits for its result share one layout
SHEETS = {"home": "workbench.css", "job": "workbench.css", "run": "run.css"}


def render(template: str, **context: Any) -> str:
    css = page_css("dashboard")
    if template in SHEETS:
        css += "\n" + (PACKAGE_DIR / "static" / SHEETS[template]).read_text(encoding="utf-8")
    return _ENV.get_template(f"dash/{template}.html.j2").render(css=css, version=__version__, **context)
