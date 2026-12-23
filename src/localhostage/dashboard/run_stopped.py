"""The answer at the top of Overview for a run that compared nothing (blocked) or only a part (incomplete)."""
from __future__ import annotations

from localhostage.dashboard.evidence_links import failed_step
from localhostage.dashboard.next_steps import RETEST, first_load_advice
from localhostage.dashboard.run_data import OTHER, SIDES, Result, RunData, step_link
from localhostage.dashboard.run_requests import failed_request
from localhostage.dashboard.run_words import Code, Phrase, not_run_text, step_error, step_text, steps_text
from localhostage.run_label import blocked_sides, open_error
from localhostage.runner import Run
from localhostage.startup_recovery import RECOVERED

FIXES = {
    "connection refused": "Start the {side} server, or correct its URL in a new check.",
    "timed out": "Check that {side} is up, or raise the timeout in a new check.",
}


def _runs(name: str, data: RunData) -> dict[str, Run | None]:
    return data.runs({"variants": [name]})


def _never_opened(run: Run | None) -> bool:
    return bool(run and run.steps and not run.steps[0].ok and run.steps[0].status is None)


def _not_open(name: str, reasons: list[tuple[str, str]], data: RunData) -> Result:
    """One side, or both, never showed a page."""
    runs, (side, why) = _runs(name, data), reasons[0]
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
    closed = "both sides" if len(reasons) > 1 else side
    known = open_error(error.error) if error else ""  # then the title has it, and the exact text is in the evidence
    return Result(title, facts, detail=error.error if error and not known else "", detail_is_code=True,
                  look=(FIXES.get(why, "Check the {side} URL.").format(side=side),),
                  missing=(f"Every step, request and browser error of the page on {closed}. This is not a pass.",),
                  verify=(RETEST, f": {closed} should open, and then the comparison runs."),
                  variants=[name] if len(data.variants) > 1 else [], **step_link(name, side, runs[side]))


def blocked_result(data: RunData) -> Result:
    reasons = blocked_sides(data.report)
    if reasons:
        side = reasons[0][0]
        name = next((v["name"] for v in data.variants if _never_opened(v["runs"][side])), data.variants[0]["name"] if data.variants else "")
        made = _not_open(name, reasons, data)
        made.variants = []  # a blocked run has no variant that opened
        return made
    return Result(("One side could not be opened",), [("Nothing was compared",)], detail=_problems(data), look=("Check both URLs.",),
                  missing=("The page of at least one side. This is not a pass.",), verify=(RETEST, ": both sides should open."))


def _problems(data: RunData) -> str:
    problems = data.report.get("problems")
    return " ".join(str(p) for p in problems) if isinstance(problems, list) else ""


def _both_stopped(name: str, data: RunData) -> Result | None:
    """The same flow broke on both sides, so there is no difference to show."""
    runs = _runs(name, data)
    local, live = failed_step(runs["local"]), failed_step(runs["live"])
    if local is None or live is None:
        return None
    if local.index == live.index:
        title: Phrase = (f"Both sides stopped at step {local.index + 1}: ", step_text(local))
    else:
        title = (f"Local stopped at step {local.index + 1}, live at step {live.index + 1}",)
    gaps = [not_run_text(s, runs[s], data.planned) for s in SIDES]
    if gaps[0] and gaps[0].removesuffix("local") == gaps[1].removesuffix("live"):
        gaps = [gaps[0].removesuffix(" on local") + " on either side"]
    rest = steps_text(min(local.index, live.index) + 1, data.planned)
    return Result(title, [(g,) for g in gaps if g], detail=step_error(local), detail_is_code=True,
                  look=("Check this step in the flow file first, because it failed on both sides.",),
                  missing=(f"Whether local and live agree on {rest.lower()}. This is not a pass.",),
                  verify=(f"Run the corrected flow as a new check. {rest} should pass on both sides. Retest would repeat the old flow.",),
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
            row, after = next((r for r in v["rows"] if failed_request(r["live"])), None), first_load_advice(runs["live"], data)
            return Result(("Live timed out on its first load",), [("The one retry loaded",), ("The first failure still counts",)],
                          look=after.look, unknown=after.unknown, missing=("What the first live request would have returned. This is not a pass.",), verify=after.verify,
                          link=f"requests#{row['anchor']}" if row else "", link_text="View failed request",
                          variants=[name] if len(data.variants) > 1 else [])
    return Result(("Part of the flow was not compared",), detail=_problems(data), look=("Fix what is named above, then run the check again.",))
