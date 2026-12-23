"""What a run is called, when it ran and why it stopped, in a few words. Read from report.json only. What happened in it is in run_outcome.py."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from localhostage.demo_catalog import demo_title
from localhostage.route_name import route_note, route_title

DEMO_FLOW = ["demo_apps", "demo.flow.yaml"]  # where the built-in flow lives in the package
UNNAMED = {"Example", "Flow"}  # what a flow is called when nobody named it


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


def named(report: dict[str, Any]) -> tuple[str, str]:
    """(what a run is called, what kind of run it was). A flow nobody named goes by the page it opens: ('/search', 'Unnamed flow')."""
    what, of = checked(report), kind(report)
    if of != "flow":
        return what, "Quick Check" if of == "route" else "Built-in demo"
    if what not in UNNAMED:
        return what, "Flow"
    ran = "Example flow" if what == "Example" else "Unnamed flow"
    scope = report.get("scope")
    routes = scope.get("routes") if isinstance(scope, dict) else None
    page = str(routes[0]) if isinstance(routes, list) and routes else ""
    return (page, ran) if page not in ("", "/") else (ran, "")


def describe(report: dict[str, Any]) -> tuple[str, str]:
    """(title, one line under it) for a list of runs: 'Hotels' over '/hotels/ · location=Goa +3 · shop.example'."""
    what, ran = named(report)
    if kind(report) == "demo":
        return what, ran if what != ran else "Which one was not recorded"
    site = host(report["config"].get("live_url"))
    is_route = what.startswith(("/", "http://", "https://"))
    # a route already says that it was a Quick Check; every other kind says what it was
    return (route_title(what), _joined(route_note(what), "" if ran == "Quick Check" else ran, site)) if is_route else (what, _joined(ran, site))


def _joined(*parts: str) -> str:
    return " · ".join(p for p in parts if p)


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


# What Chromium says when a page does not open, in words. Each was triggered on loopback to see the real message.
OPEN_ERRORS = [
    (r"Timeout \d+ms exceeded", "timed out"),
    (r"ERR_CONNECTION_REFUSED", "connection refused"),
    (r"ERR_NAME_NOT_RESOLVED", "host not found"),
    (r"ERR_CONNECTION_RESET", "connection reset"),
    (r"ERR_EMPTY_RESPONSE", "empty response"),
    (r"ERR_INVALID_HTTP_RESPONSE", "not an HTTP server"),
    (r"ERR_SSL_PROTOCOL_ERROR", "no HTTPS on this port"),
    (r"ERR_CERT_\w+", "certificate not trusted"),
    (r"ERR_TOO_MANY_REDIRECTS", "too many redirects"),
    (r"ERR_UNSAFE_PORT", "port blocked by the browser"),
]


def open_error(error: str) -> str:
    """'connection refused' from what the browser said when a page did not open, or '' when it is not a known one."""
    return next((words for pattern, words in OPEN_ERRORS if re.search(pattern, error)), "")


def blocked_sides(report: dict[str, Any]) -> list[tuple[str, str]]:
    """[('live', 'timed out')] from the problems a blocked run recorded. Empty when they do not say which side it was."""
    problems = report.get("problems")
    sides = []
    for problem in problems if isinstance(problems, list) else []:
        found = re.match(r"Could not open the (local|live) URL (.*)", str(problem), re.S)
        if found:
            sides.append((found[1], open_error(found[2]) or "could not be opened"))
    return sides


# What can go wrong with a request that went to the wrong host. The host is what needs fixing then, not this.
HOST_SYMPTOMS = {"cors_blocked", "request_failed", "http_error_status", "mixed_content"}


def _request_refs(finding: dict[str, Any]) -> set[str]:
    return {e["ref"] for e in finding.get("evidence", []) if e.get("ref") and e.get("kind") == "request"}


def lead_finding(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """The finding to lead with: the strongest, or the wrong host behind it when both are about the same request and as serious."""
    first = findings[0]
    if first.get("check_id") in HOST_SYMPTOMS:
        for f in findings[1:]:
            if f.get("check_id") == "wrong_api_host" and f.get("severity") == first.get("severity") and _request_refs(f) & _request_refs(first):
                return f
    return first
