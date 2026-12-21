"""View helpers for the HTML pages. They only reshape report.json and run.json data; nothing new is measured here."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from localhostage.capture import RequestRecord
from localhostage.models import Severity

SERIOUS = ("high", "medium")


def nice_time(created: Any) -> str:
    """'2026-12-20T16:31:05' -> '20 Dec 2026, 16:31:05'. Anything unparseable is shown as it is."""
    try:
        return datetime.fromisoformat(str(created)).strftime("%d %b %Y, %H:%M:%S").lstrip("0")
    except ValueError:
        return str(created)


def severity_counts(findings: list[dict[str, Any]]) -> list[tuple[str, int]]:
    counts = Counter(f.get("severity") for f in findings if isinstance(f, dict))
    return [(s.value, counts[s.value]) for s in Severity if counts[s.value]]


def headline(findings: list[dict[str, Any]], status: str = "complete", scope: dict[str, Any] | None = None) -> str:
    """The report's h1: what the run means, in one line. A pass names what was checked, not more."""
    if status == "blocked":
        return "Comparison blocked: one side could not be opened."
    if status == "incomplete":
        return "Comparison incomplete: part of the flow was not compared."
    if any(f.get("severity") in SERIOUS for f in findings):
        return "Live behaves differently from local."
    if findings:
        return "No serious differences between local and live."
    if scope and scope.get("kind") == "quick" and scope.get("routes"):
        return f"No findings on {scope['routes'][0]}"
    return "No findings on this flow."


def report_scope(report: dict[str, Any]) -> dict[str, Any] | None:
    """The stored scope; a Quick Check run from before scope was stored still knows its route."""
    if isinstance(report.get("scope"), dict):
        return report["scope"]
    quick = report.get("quick_check")
    return {"kind": "quick", "routes": [quick["path"]]} if isinstance(quick, dict) and quick.get("path") else None


def cited_by(findings: list[dict[str, Any]]) -> dict[str, list[str]]:
    """URL or file -> check ids whose evidence points at it."""
    refs: dict[str, list[str]] = {}
    for f in findings:
        for e in f.get("evidence", []):
            ids = refs.setdefault(e["ref"], []) if e.get("ref") else None
            if ids is not None and f.get("check_id") not in ids:
                ids.append(f["check_id"])
    return refs


def _failed(r: RequestRecord) -> bool:
    return bool(r.failure) or (r.status is not None and r.status >= 400)


def row_state(row: dict[str, Any], refs: dict[str, list[str]]) -> tuple[str, list[str]]:
    """How one local/live request pair compares.

    cited    a finding's evidence points at this request
    differs  it failed on one side and not on the other
    one-side it was only made on one side
    same     none of the above (not a claim that the two are identical)
    """
    cited: list[str] = []
    for r in (row["local"], row["live"]):
        if r is not None:
            cited += [c for c in refs.get(r.url, []) if c not in cited]
    if cited:
        return "cited", cited
    if row["local"] is None or row["live"] is None:
        return "one-side", []
    if _failed(row["local"]) != _failed(row["live"]):
        return "differs", []
    return "same", []


def trace(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Positions and counts for the request trace figure (one per variant)."""
    n = len(rows)
    marks = []
    for i, row in enumerate(rows):
        marks.append({
            "pos": round((i + 0.5) / n * 100, 2),  # percent along the lane
            "step": round(i / max(n - 1, 1), 3),  # 0..1, drives the arrival delay
            "state": row["state"],
            "local": row["local"] is not None,
            "live": row["live"] is not None,
        })
    flagged = [r for r in rows if r["state"] in ("cited", "differs")]  # one side only is not a failure by itself
    ids: list[str] = []
    for r in flagged:
        ids += [c for c in r["cited"] if c not in ids]
    return {"marks": marks, "total": n, "flagged": len(flagged),
            "one_side": sum(r["state"] == "one-side" for r in rows), "ids": ids}
