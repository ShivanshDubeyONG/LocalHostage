"""One run in a few words, for lists of runs: what was checked, when, and what happened. Read from report.json only."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from localhostage.demo_catalog import demo_title
from localhostage.report_html import sorted_findings

DEMO_FLOW = ["demo_apps", "demo.flow.yaml"]  # where the built-in flow lives in the package
BARE = {"/", "Example", "Flow"}  # the front page, and the names a flow has when nobody named it


def _path_parts(report: dict[str, Any]) -> list[str]:
    # the flow is stored as a path from the machine that ran it, so both separators can turn up
    return re.split(r"[\\/]", str(report["config"].get("flow") or ""))


def flow_title(name: str, file: str = "") -> str:
    """'Hotel search' from a flow called hotel-search. A flow without its own name is called after its file."""
    if not name or name == "flow":
        name = re.sub(r"(\.flow)?\.ya?ml$", "", file) or "flow"
    if " " not in name:
        name = re.sub(r"[-_]+", " ", name).strip() or name
    return name[:1].upper() + name[1:]


def kind(report: dict[str, Any]) -> str:
    """'demo', 'route' (a Quick Check) or 'flow'. The first demo runs did not say they were demos, but their flow does."""
    demo = report.get("demo")
    if (isinstance(demo, dict) and demo.get("broken")) or _path_parts(report)[-2:] == DEMO_FLOW:
        return "demo"
    quick = report.get("quick_check")
    return "route" if isinstance(quick, dict) and quick.get("path") else "flow"


def checked(report: dict[str, Any]) -> str:
    """'/search' for a Quick Check, 'Hotel search' for a flow, 'Wrong API host' for a demo."""
    of = kind(report)
    if of == "demo":
        demo = report.get("demo")
        return demo_title(str(demo["broken"])) if isinstance(demo, dict) and demo.get("broken") else "Built-in demo"
    if of == "route":
        return str(report["quick_check"]["path"])
    scope = report.get("scope")
    name = scope.get("flow") if isinstance(scope, dict) else ""
    return flow_title(str(name or ""), _path_parts(report)[-1])


def describe(report: dict[str, Any]) -> tuple[str, str]:
    """(title, one line of context) for a list of runs. The title is what was checked, on the site the context names.
    When that says nothing by itself, the route or the live site leads and the context says what ran on it."""
    what, of = checked(report), kind(report)
    if of == "demo":
        return what, ""
    site = host(report["config"].get("live_url"))
    if what not in BARE:
        ran = "Quick Check" if of == "route" else "Flow"
        return what, f"{ran} on {site}" if site else ran
    if of == "route":
        return (site, "Quick Check of /") if site else (what, "Quick Check")
    ran = "Example flow" if what == "Example" else "Unnamed flow"
    scope = report.get("scope")
    routes = scope.get("routes") if isinstance(scope, dict) else None
    page = str(routes[0]) if isinstance(routes, list) and routes else ""
    if page not in ("", "/"):
        return page, f"{ran} on {site}" if site else ran
    return (site, ran) if site else (what, "")


def when(created: Any) -> tuple[str, str]:
    """('22 Dec 2026', '02:48'). The seconds are in the run's folder name. Anything unparseable is the day as it is."""
    try:
        at = datetime.fromisoformat(str(created))
    except ValueError:
        return str(created), ""
    return at.strftime("%d %b %Y").lstrip("0"), at.strftime("%H:%M")


def host(url: Any) -> str:
    """'app.example.com' from a URL, or the text as it is when it has no host."""
    try:
        return urlsplit(str(url or "")).netloc or str(url or "")
    except ValueError:
        return str(url)


def result(report: dict[str, Any]) -> str:
    """The outcome beside the verdict word: why there is none, or the strongest finding."""
    if report.get("verdict") == "blocked":
        return "One side could not be opened"
    if report.get("verdict") == "incomplete":
        return "Part of the flow was not compared"
    findings = sorted_findings([f for f in report["findings"] if isinstance(f, dict)])
    if not findings:
        return "No differences found"
    title = str(findings[0].get("title") or findings[0].get("check_id") or "Finding")
    return title if len(findings) == 1 else f"{title}, and {len(findings) - 1} more"
