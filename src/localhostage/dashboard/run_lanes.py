"""The two lines on Run Overview: one row per step, local on the left and live on the right.

Everything comes from run.json and report.json. The first-difference marker follows the evidence the
findings cite; it is never guessed from timing (the runs record none per step).
"""
from __future__ import annotations

from typing import Any, Callable
from urllib.parse import urlsplit

from localhostage.runner import Run, StepResult

SIDES = ("local", "live")
SERIOUS = ("high", "medium")
BROWSER_ROW = "browser"  # the row for evidence that no step owns (console errors, requests)


def _short(text: str, n: int = 80) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _step_text(step: StepResult) -> str:
    if step.kind == "goto" and step.status is not None:
        path = urlsplit(step.final_url).path or "/" if step.final_url else ""
        return f"HTTP {step.status} {path}".strip()
    return _short(step.args.get("selector") or step.args.get("value") or "")


def _stopped_at(run: Run) -> int | None:
    failed = next((s for s in run.steps if not s.ok), None)
    return failed.index + 1 if failed else None


def _cell(run: Run | None, step: StepResult | None, link: Callable[[int], str]) -> dict[str, Any]:
    if run is None:
        return {"state": "unavailable", "word": "unavailable", "kind": "", "text": "no run.json for this side", "href": ""}
    if step is None:
        stopped = _stopped_at(run)
        why = f"stopped at step {stopped}" if stopped else "no step recorded"
        # an unreached step has no record of its own; the link goes to the step that stopped the side
        return {"state": "unreached", "word": "not reached", "kind": "", "text": why, "href": link(stopped - 1) if stopped else ""}
    text = _step_text(step) if step.ok else _short(step.error or _step_text(step))
    return {"state": "ok" if step.ok else "failed", "word": "ok" if step.ok else "failed",
            "kind": step.kind, "text": text, "href": link(step.index)}


def _divergence(findings: list[dict[str, Any]], variant: str, first_variant: str) -> dict[str, Any] | None:
    """The finding evidence the marker follows. A step in this variant wins, the earliest one."""
    pool = [f for f in findings if f.get("severity") in SERIOUS] or findings[:1]
    best: tuple[int, dict[str, Any], dict[str, Any]] | None = None
    for f in pool:
        for e in f.get("evidence", []):
            if isinstance(e.get("step_index"), int) and (e.get("variant") or first_variant) == variant:
                if best is None or e["step_index"] < best[0]:
                    best = (e["step_index"], f, e)
    if best:
        return {"row": best[0], "finding": best[1], "evidence": best[2]}
    if variant == first_variant and findings:
        linked = next((e for e in findings[0].get("evidence", []) if e.get("link")), None)
        return {"row": BROWSER_ROW, "finding": findings[0], "evidence": linked}
    return None


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _browser_row(name: str, runs: dict[str, Run | None]) -> dict[str, dict[str, Any]]:
    """What the page logged on each side, linked to the console and the requests it counts."""
    row: dict[str, dict[str, Any]] = {}
    for side in SIDES:
        run = runs[side]
        if run is None:
            row[side] = {"state": "unavailable"}
            continue
        errors = sum(1 for c in run.console if c.type == "error") + len(run.page_errors)
        row[side] = {"state": "unreached" if _stopped_at(run) else "ok", "errors": errors, "errors_text": _count(errors, "browser error"),
                     "requests_text": _count(len(run.requests), "request"), "console": f"steps#console-{name}-{side}"}
    return row


def _live_path(rows: list[dict[str, Any]], marker: dict[str, Any] | None) -> str:
    """Set where the live line runs in each row: beside local, turning away, or apart. Returns the same for the page row."""
    turn = marker["row"] if marker else None
    if turn == BROWSER_ROW:
        turn = len(rows)
    for i, row in enumerate(rows):
        row["path"] = "together" if turn is None or i < turn else "turns" if i == turn else "apart"
    return "together" if turn is None else "turns" if turn == len(rows) else "apart"


def lanes_for(variant: dict[str, Any], findings: list[dict[str, Any]], first_variant: str,
              anchor: Callable[[str, str, int], str], attempts: list[str] | None, planned: int = 0) -> dict[str, Any]:
    name, runs = variant["name"], variant["runs"]
    steps = {s: runs[s].steps if runs[s] else [] for s in SIDES}
    # steps the flow planned but a side never recorded still get a row, so they show as not reached
    total = max(planned, *(len(v) for v in steps.values()))
    rows = []
    for i in range(total):
        cells = {}
        for side in SIDES:
            step = steps[side][i] if i < len(steps[side]) else None
            cells[side] = _cell(runs[side], step, lambda n, side=side: f"steps#{anchor(name, side, n)}")
        # the retry only ever applies to the first live page load, which is the first step
        if i == 0 and attempts and cells["live"]["state"] != "unavailable":
            cells["live"]["attempts"] = attempts
        rows.append({"n": i + 1, "cells": cells, "differs": cells["local"]["state"] != cells["live"]["state"]})
    marker = _divergence(findings, name, first_variant)
    return {"name": name, "rows": rows, "marker": marker, "browser": _browser_row(name, runs), "browser_path": _live_path(rows, marker),
            "opened": {s: runs[s].url if runs[s] else "" for s in SIDES},
            "first_row": marker["row"] if marker and isinstance(marker["row"], int) else None}
