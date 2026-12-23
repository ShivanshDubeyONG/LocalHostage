from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from localhostage import __version__
from localhostage.models import Severity
from localhostage.report_html import HTML_FILE, PACKAGE_DIR, page_css
from localhostage.report_view import nice_time
from localhostage.run_label import blocked_sides, checked, describe, host, kind, when
from localhostage.run_outcome import outcome
from localhostage.runs import RunsError, list_run_dirs, load_report
from localhostage.site_name import site_name

INDEX_FILE = "index.html"


def _row(run_dir: Path) -> dict[str, Any]:
    link = f"{quote(run_dir.name)}/{HTML_FILE}" if (run_dir / HTML_FILE).is_file() else ""
    row: dict[str, Any] = {"name": run_dir.name, "link": link, "readable": False}
    try:
        report = load_report(run_dir)
    except RunsError:
        return row
    counts = Counter(f.get("severity") for f in report["findings"] if isinstance(f, dict))
    config = report.get("config") if isinstance(report.get("config"), dict) else {}
    demo = report.get("demo") if isinstance(report.get("demo"), dict) else {}
    day, clock = when(report.get("created", "?"))
    title, context = describe(report)
    what, detail = outcome(report)
    site = host(config.get("live_url"))
    row.update(
        readable=True,
        created=str(report.get("created", "?")).replace("T", " "),
        when=nice_time(report.get("created", "?")),
        verdict=str(report.get("verdict", "?")),
        total=len(report["findings"]),
        counts=", ".join(f"{counts[s.value]} {s.value}" for s in Severity if counts[s.value]),
        serious=counts["high"] + counts["medium"],
        live=str(config.get("live_url", "")),
        demo=str(demo.get("broken", "")),
        title=title,
        context=context,
        checked=checked(report),
        site=site,
        project=site_name(site),
        kind=kind(report),
        day=day,
        clock=clock,
        result=what,
        detail=detail,
        unexplained=report.get("verdict") == "blocked" and not blocked_sides(report),
    )
    return row


def build_rows(out_dir: str | Path) -> list[dict[str, Any]]:
    """One row per run folder, newest first. A missing or empty runs folder gives no rows."""
    try:
        dirs = list_run_dirs(out_dir)
    except RunsError:
        return []
    return [_row(d) for d in reversed(dirs)]


def render_index(out_dir: str | Path) -> str:
    # autoescape=True on purpose, same as the report: ".html.j2" would not match select_autoescape
    env = Environment(loader=FileSystemLoader(PACKAGE_DIR / "templates"), autoescape=True)
    return env.get_template("index.html.j2").render(rows=build_rows(out_dir), css=page_css("index"), version=__version__)


def write_index(out_dir: str | Path) -> Path:
    path = Path(out_dir) / INDEX_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_index(out_dir), encoding="utf-8")
    return path
