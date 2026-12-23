"""The one comparison on Overview: a row per step, what Local did and what Live did, then what the browser logged.

Rows come from run.json. The marked row follows the evidence of the finding the page leads with, never a guess about timing.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urljoin, urlsplit

from localhostage.dashboard.evidence_links import failed_step, request_row, step_anchor
from localhostage.dashboard.run_data import SIDES, Result, RunData
from localhostage.dashboard.run_steps import same_as
from localhostage.dashboard.run_words import count, cut, request_text, step_error, step_target
from localhostage.run_label import open_error
from localhostage.runner import Run, StepResult

SHORT_FLOW = 6  # a longer flow gets its uneventful stretches folded into one row
MAX_ERRORS = 4
GONE = {"state": "gone", "word": "No record", "note": "run.json is missing"}


def _cell(state: str, word: str, note: str = "", href: str = "", code: bool = False) -> dict[str, Any]:
    return {"state": state, "word": word, "note": note, "href": href, "code": code}


def _asked_path(run: Run, step: StepResult) -> str:
    return urlsplit(urljoin(run.url.rstrip("/") + "/", step.args.get("value", ""))).path


def _step_cell(name: str, side: str, run: Run | None, index: int, retried: bool) -> dict[str, Any]:
    if run is None:
        return dict(GONE)
    stopped = failed_step(run)
    if index >= len(run.steps):
        if stopped is None:
            return _cell("not-run", "No record")
        return _cell("not-run", "Not run", f"stopped at step {stopped.index + 1}", f"steps#{step_anchor(name, side, stopped.index)}")
    step = run.steps[index]
    note = "on the retry" if retried else ""
    if step.kind == "goto" and step.status is not None:
        note = note if step.ok else "stopped here"
        if step.ok and step.redirects and (path := urlsplit(step.final_url).path) != _asked_path(run, step):
            note = f"ended at {cut(path, 60)}"
        bad = step.status >= 400
        return _cell("failed" if bad else "ok", f"HTTP {step.status}", note, f"steps#{step_anchor(name, side, index)}" if bad else "", True)
    if step.ok:
        return _cell("ok", "Loaded" if step.kind == "goto" else "Passed", note)
    known = step.kind == "goto" and open_error(step.error)
    return {**_cell("failed", "Did not open" if known else "Failed", step_error(step), f"steps#{step_anchor(name, side, index)}"), "exact": not known}


def _step_rows(variant: dict[str, Any], data: RunData) -> list[dict[str, Any]]:
    name, runs = variant["name"], variant["runs"]
    rows = []
    for i in range(data.planned):
        step: StepResult | None = next((r.steps[i] for r in runs.values() if r and i < len(r.steps)), None)
        cells = {s: _step_cell(name, s, runs[s], i, i == 0 and s == "live" and name in data.retried) for s in SIDES}
        rows.append({"first": i + 1, "last": i + 1, "kind": step.kind if step else "", "text": step_target(step) if step else "", "cells": cells})
    return rows


def _fold(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Neighbouring rows where nothing happened, or that never ran, become one row such as 'Steps 1-7'."""
    folded: list[dict[str, Any]] = []
    for row in rows:
        states = [c["state"] for c in row["cells"].values()]
        quiet = not row.get("marked") and set(states) <= {"ok", "not-run"} and not any(c["note"] for c in row["cells"].values() if c["state"] == "ok")
        quiet = quiet and (len(rows) > SHORT_FLOW or not row["kind"])  # nobody recorded what a step was that neither side reached
        if quiet and folded and folded[-1]["states"] == states:
            last = folded[-1]
            words = {s: c if c["word"] == row["cells"][s]["word"] else {**c, "word": "Passed", "code": False} for s, c in last["cells"].items()}
            last.update(last=row["last"], kind="", text="", cells=words)
        else:
            folded.append({**row, "states": states if quiet else None})
    return folded


def _error_cell(name: str, side: str, run: Run | None, sides: list[str], text: str = "") -> dict[str, Any]:
    if run is None:
        return dict(GONE)
    if side in sides:
        about = same_as(run, text)
        return _cell("logged", "Logged", f"about {about}" if about else "", f"steps#console-{name}-{side}")
    stopped = failed_step(run)
    if stopped is not None and stopped.index == 0:  # its scripts never ran, so silence means nothing
        return _cell("not-run", "Cannot be compared", "stopped at step 1")
    return _cell("ok", "Not logged", f"stopped at step {stopped.index + 1}" if stopped else "")


def _error_rows(variant: dict[str, Any], errors: list[dict[str, Any]], lead: dict[str, Any] | None) -> list[dict[str, Any]]:
    name, runs = variant["name"], variant["runs"]
    cited = [str(e.get("detail", "")) for e in lead["evidence"] if e.get("kind") == "console"] if lead and name in lead["variants"] else []
    rows = [{"kind": e["kind"], "text": cut(e["text"].split("\n", 1)[0], 160), "cells": {s: _error_cell(name, s, runs[s], e["sides"], e["text"]) for s in SIDES},
             "marked": e["sides"] == ["live"] and any(c.startswith(e["text"]) for c in cited), "one_side": len(e["sides"]) == 1}
            for e in errors if e["variant"] == name]
    rows.sort(key=lambda r: (not r["marked"], not r["one_side"]))
    if rows:
        return rows
    cells = {s: _error_cell(name, s, runs[s], []) for s in SIDES}
    return [{"kind": "", "text": "", "label": "Browser errors", "cells": {s: {**c, "word": "None logged"} if c["state"] == "ok" else c for s, c in cells.items()}}]


def _lead_row(variant: dict[str, Any], result: Result) -> dict[str, Any] | None:
    """The request the page leads with, when no step owns it."""
    lead = result.finding
    if result.row is not None and any(r is result.row for r in variant["rows"]):
        return result.row
    if lead is None or variant["name"] not in lead["variants"] or any(isinstance(e.get("step_index"), int) for e in lead["evidence"]):
        return None
    row = next((r for e in lead["evidence"] if (r := request_row(variant, e)) and r["live"]), None)
    return None if row is None or row["live"].resource_type == "document" else row


def _request_rows(variant: dict[str, Any], result: Result) -> list[dict[str, Any]]:
    row = _lead_row(variant, result)
    if row is None:
        return []
    cells = {}
    for side in SIDES:
        r = row[side]
        bad = r is not None and (bool(r.failure) or (r.status or 0) >= 400)
        word = "Not requested" if r is None else f"HTTP {r.status}" if r.status is not None else "No answer"
        cells[side] = _cell("failed" if bad else "ok", word, cut(r.failure, 80) if r else "", f"requests#{row['anchor']}" if bad else "", bool(r and r.status))
    return [{"kind": "request", "text": request_text(row["live"] or row["local"], variant["runs"]["live"]), "cells": cells, "marked": True}]


def _marked_step(name: str, result: Result, data: RunData) -> int | None:
    """The step the page leads with: the one the finding cites, or the one that stopped the side it is about."""
    lead = result.finding
    if lead is not None:
        if name not in lead["variants"]:
            return None
        cited = [e["step_index"] for e in lead["evidence"] if isinstance(e.get("step_index"), int) and e.get("variant", name) == name]
        if cited or lead.get("check_id") == "live_first_load_failed":  # only the first page load is ever retried
            return min(cited, default=0)
        found = [link for link in (result.link, *(str(e.get("link", "")) for e in lead["evidence"])) if link.startswith(f"steps#step-{name}-")]
        return int(found[0].rsplit("-", 1)[1]) if found else None
    if name in data.retried:
        return 0
    prefix = f"steps#step-{name}-"
    return int(result.link.rsplit("-", 1)[1]) if result.link.startswith(prefix) else None


def compare(data: RunData, result: Result, findings: list[dict[str, Any]], errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One group of rows per variant. A variant where nothing happened is a single row."""
    groups = []
    for v in data.variants:
        name, runs, rows = v["name"], v["runs"], _step_rows(v, data)
        extra = _request_rows(v, result)
        marked = None if extra else _marked_step(name, result, data)
        if marked is not None and marked < len(rows):
            rows[marked]["marked"] = True
        logged = _error_rows(v, errors, None if extra or marked is not None else result.finding)  # one marked row is enough
        about = [f for f in findings if name in f["variants"]]
        calm = all(r is not None and r.ok and len(r.steps) == data.planned for r in runs.values()) and logged[0].get("label") and not about
        if calm and len(data.variants) > 1:
            done = {s: _cell("ok", "Passed") for s in SIDES}
            groups.append({"name": name, "calm": True, "rows": [{"kind": "", "text": "", "label": f"all {count(data.planned, 'step')}", "cells": done}]})
            continue
        groups.append({"name": name, "calm": False, "rows": _fold(rows) + extra + logged[:MAX_ERRORS], "more": max(0, len(logged) - MAX_ERRORS)})
    return sorted(groups, key=lambda g: (not any(r.get("marked") for r in g["rows"]), g["calm"]))
