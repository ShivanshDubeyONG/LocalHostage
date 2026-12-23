"""Steps & Console: every step on both sides, and for each browser message what it can be compared with."""
from __future__ import annotations

from itertools import zip_longest
from typing import Any
from urllib.parse import quote, urljoin

from localhostage.dashboard.evidence_links import failed_step, step_anchor
from localhostage.dashboard.run_data import OTHER, SIDES
from localhostage.dashboard.run_events import answer_messages, on_error_page, repeated_errors
from localhostage.dashboard.run_words import not_run_text, completed_text, request_text, step_error, step_target, stopped_text
from localhostage.run_label import open_error
from localhostage.run_scope import error_key
from localhostage.runner import Run, StepResult

EXTRA = {"fill": "value", "press": "key", "expect_text": "text", "capture": "name"}  # what a step needs besides its selector


def load_details(run: Run, step: StepResult) -> dict[str, Any]:
    """One page load, with what a server log can be searched for: full URL, time and request id."""
    return {"url": step.final_url or urljoin(run.url.rstrip("/") + "/", step.args.get("value", "")), "status": step.status,
            "error": step.error if step.status is None else "", "request_id": step.request_id,
            "responded": step.responded_at.replace("T", " ").removesuffix("Z") + " UTC" if step.responded_at else "", "redirects": step.redirects}


def same_as(run: Run, text: str) -> str:
    """'the HTTP 500 at step 1' or 'the page error' for a console error that is about something already recorded, else ''."""
    request = answer_messages(run).get(text)
    if request is None:
        # a list keeps only the start of a long text, and a logged stack is long
        return "the page error" if any(t.startswith(text) for t in repeated_errors(run)) else ""
    step = next((s for s in run.steps if s.kind == "goto" and s.final_url == request.url and s.status == request.status), None)
    return f"the HTTP {request.status} at step {step.index + 1}" if step else f"the HTTP {request.status} for {request_text(request, run)}"


def _compared(side: str, runs: dict[str, Run | None], same: bool) -> tuple[str, str, str]:
    """(state, label, note) for a message that stands on its own."""
    name, run = OTHER[side], runs[OTHER[side]]
    if same:
        return "shared", "On both sides", "Not a difference between local and live."
    if run is None:
        return "no-compare", "Cannot be compared", f"There is no {name} record."
    stop = failed_step(run)
    if stop is not None and stop.index == 0:
        why = f"HTTP {stop.status}" if stop.status is not None else "it did not open"
        rest = f" It does not explain the {name} error." if stop.status is not None else ""
        return "no-compare", "Cannot be compared", f"{name.capitalize()} stopped at step 1 ({why}) and never ran this page.{rest}"
    note = f"{name.capitalize()} had not logged it when it stopped at step {stop.index + 1}." if stop else ""
    if on_error_page(runs[side]):
        note = "It comes from the error page this side got."
    return "one-side", f"Only on {side}", note


def browser_messages(runs: dict[str, Run | None], masks: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Each side's page errors, console errors and warnings in full, with what the other side says about them."""
    logged = {s: [("page error", e) for e in r.page_errors] + [(f"console {c.type}", c.text) for c in r.console if c.type in ("error", "warning")] if r else []
              for s, r in runs.items()}
    keys = {s: {error_key(kind, text, masks) for kind, text in found} for s, found in logged.items()}
    out: dict[str, list[dict[str, Any]]] = {s: [] for s in SIDES}
    for side, found in logged.items():
        for kind, text in found:
            state, label, note = _compared(side, runs, error_key(kind, text, masks) in keys[OTHER[side]])
            if kind == "console error" and (about := same_as(runs[side], text)):
                state, label, note = "same-event", "Same event", f"This message is about {about}."
            elif kind == "console warning":
                state, label, note = "warning", "", ""
            out[side].append({"kind": kind, "text": text, "state": state, "label": label, "note": note})
    return out


def _word(step: StepResult) -> str:
    if step.kind == "goto" and step.status is not None:
        return f"HTTP {step.status}"
    if step.ok:
        return "Loaded" if step.kind == "goto" else "Passed"
    return "Did not open" if step.kind == "goto" and open_error(step.error) else "Failed"


def _cell(name: str, side: str, step: StepResult | None, index: int, run: Run | None) -> dict[str, Any]:
    anchor = step_anchor(name, side, step.index if step else index)
    if step is None or run is None:
        stop = failed_step(run)
        return {"anchor": anchor, "step": None, "note": f"stopped at step {stop.index + 1}" if stop else "" if run else "no record"}
    is_page = step.kind == "goto"
    return {"anchor": anchor, "step": step, "word": _word(step), "code": is_page and step.status is not None,
            "load": load_details(run, step) if is_page else None, "error": "" if is_page else step.error}


def _row(name: str, runs: dict[str, Run | None], pair: tuple[StepResult | None, ...], index: int) -> dict[str, Any]:
    made: StepResult = next(s for s in pair if s)
    return {"n": made.index + 1, "text": f"{made.kind} {step_target(made)}".strip(), "extra": made.args.get(EXTRA.get(made.kind, ""), ""),
            "failed": any(s and not s.ok for s in pair), "cells": {s: _cell(name, s, step, index, runs[s]) for s, step in zip(SIDES, pair)}}


def _shots(run: Run | None, run_name: str, variant: str, side: str) -> list[dict[str, str]]:
    says = {"final": "at the end", "failure": "when the step failed"}
    return [{"name": n, "says": says.get(n, n), "src": f"/runs/{quote(run_name)}/{quote(variant)}/{side}/{quote(f)}", "anchor": f"shot-{variant}-{side}-{n}"}
            for n, f in run.screenshots.items()] if run else []


def _lead(runs: dict[str, Run | None], planned: int) -> tuple[str, list[str]]:
    """(what the Steps tab says first, what that left out)."""
    if not any(r and r.steps for r in runs.values()):
        return "No steps recorded", []
    stops = {s: failed_step(r) for s, r in runs.items()}
    down = [s for s in SIDES if stops[s]]
    if not down:
        there = [s for s in SIDES if runs[s]]
        return completed_text("both sides" if len(there) == 2 else there[0], max(len(runs[s].steps) for s in there)), []
    if len(down) == 2:
        first, second = (stops[s].index + 1 for s in SIDES)
        return (f"Both sides stopped at step {first}" if first == second else f"Local stopped at step {first}, live at step {second}"), []
    side, other = down[0], OTHER[down[0]]
    ran = runs[other]
    return stopped_text(side, runs[side]), [f for f in (completed_text(other, len(ran.steps)) if ran else "", not_run_text(side, runs[side], planned)) if f]


def steps_view(variant: dict[str, Any], run_name: str, planned: int, masks: list[str]) -> dict[str, Any]:
    name, runs = variant["name"], variant["runs"]
    pairs = zip_longest(*(runs[s].steps if runs[s] else [] for s in SIDES))
    failed = [{"side": side, "n": s.index + 1, "text": f"{s.kind} {step_target(s)}".strip(), "anchor": step_anchor(name, side, s.index),
               "reason": f"HTTP {s.status}" if s.status is not None else step_error(s)}
              for side in SIDES for s in (runs[side].steps if runs[side] else []) if not s.ok]
    messages = browser_messages(runs, masks)
    title, facts = _lead(runs, planned)
    return {"name": name, "title": title, "facts": facts, "failed": failed, "messages": messages,
            "shots": {s: _shots(runs[s], run_name, name, s) for s in SIDES},
            "rows": [_row(name, runs, pair, i) for i, pair in enumerate(pairs)],
            "to_look_at": len(failed) + sum(m["state"] == "one-side" for m in messages["live"])}
