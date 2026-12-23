"""The answer at the top of Overview for a run that compared nothing (blocked) or only a part (incomplete)."""
from __future__ import annotations

from typing import Any

from localhostage.dashboard.evidence_links import failed_step
from localhostage.dashboard.run_requests import failed_request
from localhostage.dashboard.run_result import OTHER, SIDES, Result, RunData, step_link
from localhostage.dashboard.run_words import Code, Phrase, not_run_text, step_error, step_target
from localhostage.run_label import blocked_sides
from localhostage.runner import Run
from localhostage.startup_recovery import RECOVERED

FIXES = {
    "connection refused": "Start the {side} server or correct its URL, then run the check again.",
    "timed out": "Check that {side} is up, or raise the timeout, then run the check again.",
}


def _never_opened(run: Run | None) -> bool:
    return bool(run and run.steps and not run.steps[0].ok and run.steps[0].status is None)


def _not_open(name: str, reasons: list[tuple[str, str]], data: RunData) -> Result:
    """One side, or both, never showed a page."""
    runs, (side, why) = data.runs(name), reasons[0]
    error = failed_step(runs[side])
    facts: list[Phrase] = []
    if len(reasons) > 1:
        title: Phrase = ("Local and live did not open",)
        facts += [(f"{s.capitalize()}: {w}",) for s, w in reasons]
    else:
        title = (f"{side.capitalize()} did not open: {why}",)
        other = runs[OTHER[side]]
        first = other.steps[0] if other and other.steps else None
        if first is not None and first.status is not None:
            facts.append((f"{OTHER[side].capitalize()} returned ", Code(f"HTTP {first.status}")))
    facts.append(("Nothing was compared",))
    return Result(title, facts, detail=error.error if error else "", detail_is_code=True,
                  action=FIXES.get(why, "Check the {side} URL, then run the check again.").format(side=side),
                  variants=[name] if len(data.variants) > 1 else [], **step_link(name, side, runs[side]))


def blocked_result(data: RunData) -> Result:
    reasons = blocked_sides(data.report)
    if reasons:
        side = reasons[0][0]
        name = next((v["name"] for v in data.variants if _never_opened(v["runs"][side])), data.variants[0]["name"] if data.variants else "")
        made = _not_open(name, reasons, data)
        made.variants = []  # a blocked run has no variant that opened
        return made
    return Result(("One side could not be opened",), [("Nothing was compared",)], detail=_problems(data),
                  action="Check both URLs, then run the check again.")


def _problems(data: RunData) -> str:
    problems = data.report.get("problems")
    return " ".join(str(p) for p in problems) if isinstance(problems, list) else ""


def _both_stopped(name: str, data: RunData) -> Result | None:
    """The same flow broke on both sides, so there is no difference to show."""
    runs = data.runs(name)
    local, live = failed_step(runs["local"]), failed_step(runs["live"])
    if local is None or live is None:
        return None
    if local.index == live.index:
        title: Phrase = (f"Both sides stopped at step {local.index + 1}: ", Code(f"{local.kind} {step_target(local)}".strip()))
    else:
        title = (f"Local stopped at step {local.index + 1}, live at step {live.index + 1}",)
    gaps = [not_run_text(s, runs[s], data.planned) for s in SIDES]
    if gaps[0] and gaps[0].removesuffix("local") == gaps[1].removesuffix("live"):
        gaps = [gaps[0].removesuffix(" on local") + " on either side"]
    return Result(title, [(g,) for g in gaps if g], detail=step_error(local), detail_is_code=True,
                  action="Check this step in the flow file first, because it failed on both sides.",
                  variants=[name] if len(data.variants) > 1 else [], **step_link(name, "live", runs["live"]))


def incomplete_result(data: RunData) -> Result:
    for v in data.variants:
        name, runs = v["name"], v["runs"]
        closed = [(s, step_error(runs[s].steps[0])) for s in SIDES if _never_opened(runs[s])]
        if closed:
            made = _not_open(name, closed, data)
            made.facts[-1] = ("Nothing was compared for this variant",)
            return made
        both = _both_stopped(name, data)
        if both is not None:
            return both
        attempts = runs["live"].attempts if runs["live"] else []
        if data.retried.get(name) == RECOVERED and attempts and attempts[0].outcome == "timeout":
            row = next((r for r in v["rows"] if failed_request(r["live"])), None)
            return Result(("Live timed out on its first load",), [("The one retry loaded",), ("The first failure still counts",)],
                          action="Check the live server logs for the first request.", link=f"requests#{row['anchor']}" if row else "", link_text="View failed request",
                          variants=[name] if len(data.variants) > 1 else [])
    return Result(("Part of the flow was not compared",), detail=_problems(data), action="Fix what is named above, then run the check again.")
