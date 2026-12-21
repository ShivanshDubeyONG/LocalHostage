from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from localhostage import __version__
from localhostage.compare import pair_requests
from localhostage.models import Severity
from localhostage.report_view import cited_by, headline, report_scope, nice_time, row_state, severity_counts, trace
from localhostage.run_scope import browser_errors
from localhostage.startup_recovery import startup_view
from localhostage.runner import Run, load_run

HTML_FILE = "report.html"
PACKAGE_DIR = Path(__file__).parent
SIDES = ("local", "live")
Diff = dict[str, list[dict[str, Any]]]


def page_css(page: str) -> str:
    """Shared tokens and base styles plus the page's own sheet, inlined so each page is one file."""
    static = PACKAGE_DIR / "static"
    return "\n".join((static / name).read_text(encoding="utf-8") for name in ("base.css", f"{page}.css"))


def load_side(run_dir: Path, variant: str, side: str) -> Run | None:
    try:
        return load_run(run_dir / variant / side)
    except ValueError:
        return None  # the report still renders, with a note that this run file is missing


def _screenshots(run: Run | None, run_dir: Path, variant: str, side: str) -> list[dict[str, str]]:
    """Image paths relative to report.html, so the run folder can be moved or served as it is."""
    if run is None:
        return []
    shots = []
    for name, file in run.screenshots.items():
        if (run_dir / variant / side / file).is_file():
            shots.append({"name": name, "src": f"{quote(variant)}/{side}/{quote(file)}"})
    return shots


def variant_runs(report: dict[str, Any], run_dir: str | Path) -> list[tuple[str, Run | None, Run | None]]:
    """(variant, local run, live run) for every variant in the report; a missing run.json gives None."""
    run_dir = Path(run_dir)
    names = [e["variant"] for e in report.get("runs", []) if isinstance(e, dict) and "variant" in e]
    return [(n, load_side(run_dir, n, "local"), load_side(run_dir, n, "live")) for n in names]


def request_rows(local: Run | None, live: Run | None) -> list[dict[str, Any]]:
    if local is None or live is None:
        return []
    pairing = pair_requests(local.requests, live.requests)
    rows = [{"local": a, "live": b} for a, b in pairing.pairs]
    rows += [{"local": r, "live": None} for r in pairing.only_local]
    rows += [{"local": None, "live": r} for r in pairing.only_live]
    return rows


def _problems(run: Run | None) -> list[str]:
    if run is None:
        return []
    errors = [f"console {c.type}: {c.text}" for c in run.console if c.type == "error"]
    return errors + [f"page error: {e}" for e in run.page_errors]


def sorted_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    order = [s.value for s in Severity]
    rank = lambda f: order.index(f.get("severity")) if f.get("severity") in order else len(order)
    return sorted(findings, key=rank)  # stable, so same-severity findings keep their order


def _variant_context(entry: dict[str, Any], run_dir: Path, refs: dict[str, list[str]]) -> dict[str, Any]:
    name = entry["variant"]
    runs = {side: load_side(run_dir, name, side) for side in SIDES}
    rows = request_rows(runs["local"], runs["live"])
    for row in rows:
        row["state"], row["cited"] = row_state(row, refs)
    return {
        "name": name,
        "summary": {side: entry[side] for side in SIDES},
        "rows": rows,
        "trace": trace(rows),
        "have_runs": all(runs.values()),
        "shots": {side: _screenshots(runs[side], run_dir, name, side) for side in SIDES},
        "problems": {side: _problems(runs[side]) for side in SIDES},
    }


def build_context(report: dict[str, Any], run_dir: str | Path, diff: Diff | None = None, compared_to: str = "") -> dict[str, Any]:
    run_dir = Path(run_dir)
    findings = sorted_findings(report.get("findings", []))
    refs = cited_by(findings)
    demo = report.get("demo")
    return {
        "report": report,
        "findings": findings,
        "variants": [_variant_context(e, run_dir, refs) for e in report.get("runs", [])],
        "diff": diff,
        "compared_to": compared_to,
        "headline": headline(findings, str(report.get("status", "complete")), report_scope(report)),
        "scope": report.get("scope") if isinstance(report.get("scope"), dict) else None,
        "startup": startup_view(report),
        "browser_errors": browser_errors(variant_runs(report, run_dir), (report.get("config") or {}).get("masks")),
        "counts": severity_counts(findings),
        "created": nice_time(report.get("created", "")),
        "run_name": run_dir.name,
        "demo": demo.get("broken", "") if isinstance(demo, dict) else "",
        "version": __version__,
        "css": page_css("report"),
    }


def render_report(report: dict[str, Any], run_dir: str | Path, diff: Diff | None = None, compared_to: str = "") -> str:
    # autoescape=True on purpose: select_autoescape would skip the ".html.j2" file name
    env = Environment(loader=FileSystemLoader(PACKAGE_DIR / "templates"), autoescape=True)
    template = env.get_template("report.html.j2")
    return template.render(**build_context(report, run_dir, diff, compared_to))


def write_html_report(report: dict[str, Any], run_dir: str | Path, diff: Diff | None = None, compared_to: str = "") -> Path:
    path = Path(run_dir) / HTML_FILE
    path.write_text(render_report(report, run_dir, diff, compared_to), encoding="utf-8")
    return path
