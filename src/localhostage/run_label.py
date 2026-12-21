"""One run in a few words, for lists of runs: what was checked, and what happened. Read from report.json only."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from localhostage.report_html import sorted_findings


def checked(report: dict[str, Any]) -> str:
    """'/search' for a Quick Check, 'Flow: checkout' for a flow file, 'Demo: wrong_host' for a demo."""
    demo = report.get("demo")
    if isinstance(demo, dict) and demo.get("broken"):
        return f"Demo: {demo['broken']}"
    quick = report.get("quick_check")
    if isinstance(quick, dict) and quick.get("path"):
        return str(quick["path"])
    # the flow is stored as a path from the machine that ran it, so both separators can turn up
    file = re.split(r"[\\/]", str(report["config"].get("flow") or ""))[-1]
    name = re.sub(r"(\.flow)?\.ya?ml$", "", file)
    return f"Flow: {name}" if name else "Flow"


def when(created: Any) -> str:
    """'22 Dec 2026, 02:48'. The seconds are in the run's folder name. Anything unparseable is shown as it is."""
    try:
        return datetime.fromisoformat(str(created)).strftime("%d %b %Y, %H:%M").lstrip("0")
    except ValueError:
        return str(created)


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
