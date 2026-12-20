"""Turn failed flow steps into a plain error or a finding.

A first goto that never loaded blocks the comparison. A step that fails on both sides is
almost always a mistake in the flow file (wrong selector), so the comparison is incomplete. A step that fails on one side only is a real
difference between local and live, so it is reported as a finding.
The caller adds that finding only when no other serious finding explains it.
A goto that got a 5xx page is reported by document_status instead.
"""
from __future__ import annotations

from localhostage.document_status import document_status_finding, is_document_error
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult


class CheckError(Exception):
    pass


def _failed(run: Run) -> StepResult | None:
    return next((s for s in run.steps if not s.ok), None)


def _describe(step: StepResult) -> str:
    target = step.args.get("selector") or step.args.get("value") or ""
    return f"step {step.index + 1} ({step.kind} {target})".strip()


def _hint(error: str) -> str:
    if "Timeout" in error:
        return "The page was too slow or the element never appeared; raise --timeout or fix the selector in the flow file."
    return "Check the step in the flow file."


def blocked_sides(pair: RunPair) -> list[tuple[str, str]]:
    """(side, message) for each side whose first step never loaded a page.

    A failure on the first step (the goto) means the page never loaded, unless the server
    answered with an error page: that is a finding, not a setup problem.
    """
    found = []
    for side, run in (("local", pair.local), ("live", pair.live)):
        if run.steps and not run.steps[0].ok and not is_document_error(run.steps[0]):
            error = run.steps[0].error.rstrip(".")
            found.append((side, (
                f"Could not open the {side} URL {run.url}: {error}. "
                "Check that the server is running and the URL is right"
                + (", or raise --timeout." if "Timeout" in error else ".")
            )))
    return found


def shared_failure_message(pair: RunPair) -> str | None:
    local, live = _failed(pair.local), _failed(pair.live)
    if local and live and document_status_finding(pair) is None:
        return (
            f"Variant '{pair.variant}': {_describe(local)} failed on both local and live: {local.error}. "
            f"{_hint(local.error)}"
        )
    return None


def check_first_steps(pairs: list[RunPair]) -> None:
    for pair in pairs:
        blocked = blocked_sides(pair)
        if blocked:
            raise CheckError(" ".join(message for _, message in blocked))


def check_shared_failures(pairs: list[RunPair]) -> None:
    for pair in pairs:
        message = shared_failure_message(pair)
        if message:
            raise CheckError(message)


def step_failure_findings(pairs: list[RunPair]) -> list[Finding]:
    findings = []
    for pair in pairs:
        if document_status_finding(pair) is not None:
            continue
        for side, run in (("local", pair.local), ("live", pair.live)):
            step = _failed(run)
            if step is None:
                continue
            other = "live" if side == "local" else "local"
            findings.append(
                Finding(
                    check_id="flow_step_failed",
                    title=f"A flow step failed on {side} but not on {other}",
                    severity=Severity.HIGH,
                    confidence=Confidence.HIGH,
                    summary=(
                        f"Variant '{pair.variant}': {_describe(step)} failed on {side}: {step.error} "
                        f"It worked on {other}, so the two sides behave differently."
                    ),
                    evidence=[Evidence(kind="output", detail=step.error, side=side, ref=run.url)],
                    suggested_fix=f"Open the {side} page by hand and follow the flow; the element or page is missing or slow there.",
                )
            )
    return findings
