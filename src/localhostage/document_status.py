"""Findings for a goto whose page came back as a server error (HTTP 5xx).

The runner stops a side after such a goto. Only explicit goto steps are covered;
a click that navigates to an error page still shows up as a later step failing.
"""
from __future__ import annotations

from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult


def is_document_error(step: StepResult) -> bool:
    return step.kind == "goto" and step.status is not None and step.status >= 500


def _server_error(run: Run) -> StepResult | None:
    return next((s for s in run.steps if not s.ok and is_document_error(s)), None)


def _step_at(run: Run, index: int) -> StepResult | None:
    return next((s for s in run.steps if s.index == index), None)


def evidence_detail(step: StepResult) -> str:
    # time and request id go in the detail, never the ref: retest matches findings on
    # check_id and refs, so a fresh request id must not turn one error into fixed + new
    detail = f"document returned HTTP {step.status}"
    if step.responded_at:
        detail += f" at {step.responded_at.replace('T', ' ').removesuffix('Z')} UTC"
    if step.request_id:
        detail += f", x-request-id {step.request_id}"
    return detail


def _evidence(variant: str, side: str, step: StepResult, run: Run) -> Evidence:
    url = step.final_url or run.url
    return Evidence(
        kind="request", detail=evidence_detail(step), side=side, ref=url,
        variant=variant, step_index=step.index, status=step.status,
    )


def _one_side(pair: RunPair, bad_side: str, bad: StepResult, good: StepResult) -> Finding:
    good_side = "local" if bad_side == "live" else "live"
    bad_run, good_run = (pair.live, pair.local) if bad_side == "live" else (pair.local, pair.live)
    by_side = {bad_side: bad, good_side: good}
    return Finding(
        check_id="document_http_error",
        title=f"The page returned HTTP {bad.status} on {bad_side} but HTTP {good.status} on {good_side}",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=(
            f"Variant '{pair.variant}': step {bad.index + 1} (goto {bad.args.get('value', '')}) "
            f"got HTTP {by_side['local'].status} from {by_side['local'].final_url} on local and "
            f"HTTP {by_side['live'].status} from {by_side['live'].final_url} on live. "
            f"The {bad_side} server failed while handling the page itself, so the rest of the flow "
            f"was not run on {bad_side}."
        ),
        evidence=[
            _evidence(pair.variant, bad_side, bad, bad_run),
            _evidence(pair.variant, good_side, good, good_run),
        ],
        suggested_fix=(
            f"Open {bad.final_url} and read the {bad_side} server log for that request. "
            "Look for what differs there: environment variables, database tables or data, static files."
        ),
    )


def _both_sides(pair: RunPair, local: StepResult, live: StepResult) -> Finding:
    return Finding(
        check_id="document_http_error_both",
        title="The page returned a server error on both local and live",
        severity=Severity.MEDIUM,
        confidence=Confidence.HIGH,
        summary=(
            f"Variant '{pair.variant}': step {local.index + 1} (goto {local.args.get('value', '')}) "
            f"got HTTP {local.status} from {local.final_url} on local and "
            f"HTTP {live.status} from {live.final_url} on live. Both sides fail, so this is not a "
            "difference between local and live, and the rest of the flow was not compared."
        ),
        evidence=[
            _evidence(pair.variant, "local", local, pair.local),
            _evidence(pair.variant, "live", live, pair.live),
        ],
        suggested_fix="Fix the error on local first (its server log has the traceback), then run the check again.",
    )


def document_status_finding(pair: RunPair) -> Finding | None:
    """A finding when a goto hit a 5xx on one or both sides, at a step the other side also reached."""
    for bad_side, bad_run, other_run in (("live", pair.live, pair.local), ("local", pair.local, pair.live)):
        bad = _server_error(bad_run)
        if bad is None:
            continue
        other = _step_at(other_run, bad.index)
        if other is None or other.status is None:
            return None  # the other side never got this far; the plain step failure covers it
        if is_document_error(other):
            local, live = (other, bad) if bad_side == "live" else (bad, other)
            return _both_sides(pair, local, live)
        return _one_side(pair, bad_side, bad, other)
    return None


def document_findings(pairs: list[RunPair]) -> list[Finding]:
    return [f for f in (document_status_finding(p) for p in pairs) if f is not None]
