"""What a run actually covered, and the browser errors each side logged.

Neither changes the verdict or the exit code. They are there so a pass says what it is a pass of,
and so errors that both sides share are not hidden just because they are not a difference.
"""
from __future__ import annotations

from typing import Any

from localhostage.checks.page import ORIGIN_RE
from localhostage.compare import mask_text
from localhostage.flow import Flow
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult

MAX_TEXT = 300


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _step(run: Run, index: int) -> StepResult | None:
    return next((s for s in run.steps if s.index == index), None)


def _compared(pair: RunPair, index: int) -> StepResult | None:
    """The local step at this index if it can be compared: a goto both sides got a status for,
    or any other step that worked on both sides."""
    local, live = _step(pair.local, index), _step(pair.live, index)
    if local is None or live is None:
        return None
    if local.kind == "goto":
        return local if local.status is not None and live.status is not None else None
    return local if local.ok and live.ok else None


def _why_stopped(step: StepResult) -> str:
    # a goto that got an error status says so; the full error repeats the whole URL
    if step.kind == "goto" and step.status is not None:
        return f"HTTP {step.status}"
    return step.error[:120]


def _not_run(run: Run, planned: int) -> str:
    """'steps 3-4 (it stopped at step 2, ...)' for a run that did not reach the end of the flow, else ''."""
    if len(run.steps) >= planned:
        return ""
    stop = next((s for s in run.steps if not s.ok), None)
    first, last = len(run.steps) + 1, planned
    steps = f"step {first}" if first == last else f"steps {first}-{last}"
    why = f" (it stopped at step {stop.index + 1}, {stop.kind}: {_why_stopped(stop)})" if stop else ""
    return steps + "|" + why


def _skipped(pair: RunPair, planned: int) -> list[str]:
    local, live = _not_run(pair.local, planned), _not_run(pair.live, planned)
    if local and local == live:
        steps, why = local.split("|", 1)
        return [f"variant '{pair.variant}': {steps} not run on local or live{why}"]
    notes = []
    for side, gap in (("local", local), ("live", live)):
        if gap:
            steps, why = gap.split("|", 1)
            notes.append(f"variant '{pair.variant}': {steps} not run on {side}{why}")
    return notes


def build_scope(flow: Flow, pairs: list[RunPair], quick_path: str | None = None) -> dict[str, Any]:
    planned = len(flow.steps)
    routes: list[str] = []
    interactions = 0
    skipped: list[str] = []
    for pair in pairs:
        for index in range(planned):
            step = _compared(pair, index)
            if step is None:
                continue
            if step.kind == "goto":
                if step.args["value"] not in routes:
                    routes.append(step.args["value"])
            else:
                interactions += 1
        skipped += _skipped(pair, planned)
    summary = f"{_plural(len(routes), 'route')} checked · {_plural(interactions, 'interaction')} executed"
    if len(pairs) > 1:
        summary += f" · {_plural(len(pairs), 'variant')}"
    if quick_path is not None:
        outside = "Other routes and flows were outside this run."
    else:
        outside = (f"Only the {_plural(planned, 'step')} of the flow '{flow.name}' were run; "
                   "other routes and interactions were outside this run.")
    return {
        "kind": "quick" if quick_path is not None else "flow",
        "flow": "" if quick_path is not None else flow.name,
        "routes": routes,
        "interactions": interactions,
        "variants": len(pairs),
        "planned_steps": planned,
        "summary": summary,
        "outside": outside,
        "skipped": skipped,
    }


def _errors(run: Run) -> list[tuple[str, str]]:
    return ([("page error", e) for e in run.page_errors]
            + [("console error", c.text) for c in run.console if c.type == "error"])


def error_key(kind: str, text: str, masks: list[str]) -> tuple[str, str]:
    # local and live differ in host and port, so the origin is left out, as page_error_live does
    return kind, mask_text(ORIGIN_RE.sub("<origin>", text), masks)


def _stopped_early(run: Run) -> StepResult | None:
    return next((s for s in run.steps if not s.ok), None)


def _where(sides: list[str], local: Run | None, live: Run | None) -> tuple[str, str]:
    if len(sides) == 2:
        return "both", "Seen on local and live, so it is not a local/live difference."
    other_side, other = ("live", live) if sides == ["local"] else ("local", local)
    if other is None:
        return f"{sides[0]} only", f"There is no {other_side} record to compare with."
    stop = _stopped_early(other)
    if stop is not None and stop.index == 0:
        return f"{sides[0]} only", (f"{other_side.capitalize()} stopped at step 1 ({_why_stopped(stop)}), "
                                    "so it never ran the page's scripts; this cannot be compared.")
    return f"{sides[0]} only", f"Not seen on {other_side}."


def browser_errors(variants: list[tuple[str, Run | None, Run | None]], masks: list[str] | None = None) -> list[dict[str, Any]]:
    """Page errors and console errors per variant, each marked as seen on both sides or on one."""
    found: list[dict[str, Any]] = []
    for name, local, live in variants:
        seen: dict[tuple[str, str], dict[str, Any]] = {}
        for side, run in (("local", local), ("live", live)):
            for kind, text in _errors(run) if run else []:
                entry = seen.setdefault(error_key(kind, text, masks or []), {"variant": name, "kind": kind, "text": text[:MAX_TEXT], "sides": []})
                if side not in entry["sides"]:
                    entry["sides"].append(side)
        for entry in seen.values():
            entry["where"], entry["note"] = _where(entry["sides"], local, live)
            found.append(entry)
    return found


def format_errors(errors: list[dict[str, Any]]) -> str:
    if not errors:
        return "Browser errors: none logged on either side."
    lines = ["Browser errors (shown for information; they do not change the verdict):"]
    for e in errors:
        lines.append(f"  {e['kind']}, {e['where']}: {e['text']}")
        lines.append(f"      {e['note']}")
    return "\n".join(lines)


def format_scope(scope: dict[str, Any]) -> str:
    routes = f" ({', '.join(scope['routes'])})" if scope["routes"] else ""
    # the middle dot is for the HTML pages; a Windows console with a legacy code page garbles it
    summary = scope["summary"].replace(" · ", ", ")
    lines = [f"Scope: {summary}{routes}. {scope['outside']}"]
    lines += [f"  Not run: {s}" for s in scope["skipped"]]
    return "\n".join(lines)
