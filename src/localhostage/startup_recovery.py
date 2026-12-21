"""What the live startup retry means for a run: its verdict, its findings and how it is shown.

A retry that recovers never turns the run into a pass: the first failure keeps the exit code it
would have had without the retry (a 502/503/504 is a high finding, a timeout is an incomplete run).
Nothing here says why the first try failed.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run
from localhostage.startup_retry import HTTP_ERROR, OK, TIMEOUT, Attempt

RECOVERED, FAILED_AGAIN, NOT_NEEDED, NOT_RETRIED = "recovered", "failed_again", "not_needed", "not_retried"
RESULTS = (RECOVERED, FAILED_AGAIN, NOT_NEEDED, NOT_RETRIED)
LABELS = {
    RECOVERED: "Recovered on retry",
    FAILED_AGAIN: "Failed again",
    NOT_NEEDED: "First load worked, no retry needed",
    NOT_RETRIED: "Not retried",
}
OUTCOMES = (OK, HTTP_ERROR, TIMEOUT, "error")


def result_of(attempts: list[Attempt]) -> str:
    if len(attempts) >= 2:
        return RECOVERED if attempts[1].outcome == OK else FAILED_AGAIN
    return NOT_NEEDED if attempts and attempts[0].outcome == OK else NOT_RETRIED


def describe(outcome: str, status: int | None, elapsed_ms: float) -> str:
    ms = f"{elapsed_ms:g} ms"
    if outcome == TIMEOUT:
        return f"timed out after {ms}"
    if outcome == "error":
        return f"browser error after {ms}"
    return f"HTTP {status} after {ms}" if status is not None else f"loaded after {ms}"


def _first_load_failure(pair: RunPair) -> Attempt | None:
    """The first attempt when the retry recovered, else None."""
    attempts = pair.live.attempts
    return attempts[0] if result_of(attempts) == RECOVERED else None


def check_view(pair: RunPair) -> RunPair:
    """The pair as the network checks should see it: without the first live document request.

    That request belongs to the attempt that was retried; the retry section reports it, and
    left in, an aborted timeout would look like a failed request on the page that finally loaded.
    run.json keeps it either way.
    """
    live = pair.live
    if len(live.attempts) < 2 or not live.requests or live.requests[0].resource_type != "document":
        return pair
    return replace(pair, live=replace(live, requests=live.requests[1:]))


def recovery_finding(pair: RunPair) -> Finding | None:
    """A recovery after a 502/503/504 is still a failure (as it was without the retry)."""
    first = _first_load_failure(pair)
    if first is None or first.outcome != HTTP_ERROR:
        return None
    second = pair.live.attempts[1]
    return Finding(
        check_id="live_first_load_failed",
        title=f"The live page returned HTTP {first.status} on its first load and loaded on retry",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=(
            f"Variant '{pair.variant}': the first live load {describe(first.outcome, first.status, first.elapsed_ms)}; "
            f"the one retry {describe(second.outcome, second.status, second.elapsed_ms)}. The retry shows the page can "
            "load, not why the first try failed, and a visitor who arrived at that moment would have seen the error."
        ),
        evidence=[Evidence(kind="request", detail=f"first attempt: HTTP {first.status}", side="live", ref=pair.live.url,
                           variant=pair.variant, status=first.status)],
        suggested_fix="Read the live server log for the time of the first request, and check whether the app was starting or restarting.",
    )


def recovery_problem(pair: RunPair) -> str | None:
    """A recovery after a timeout: without the retry this run was blocked, so it still is not a pass."""
    first = _first_load_failure(pair)
    if first is None or first.outcome != TIMEOUT:
        return None
    return (
        f"Variant '{pair.variant}': the first live load {describe(first.outcome, first.status, first.elapsed_ms)} "
        "and only the retry loaded. Without the retry this run could not open live, so it is not reported as a pass."
    )


def startup_report(pairs: list[RunPair]) -> dict[str, Any]:
    """What report.json stores. Only a run made with --retry-live-once has this."""
    return {
        "enabled": True,
        "variants": [
            {"variant": p.variant, "result": result_of(p.live.attempts),
             "attempts": [{"number": a.number, "outcome": a.outcome, "status": a.status, "elapsed_ms": a.elapsed_ms}
                          for a in p.live.attempts]}
            for p in pairs
        ],
    }


def startup_view(report: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Display data for the CLI, report and dashboard; None for a run without the retry (older runs, or flag off)."""
    data = report.get("startup_retry")
    if not isinstance(data, dict) or not data.get("enabled") or not isinstance(data.get("variants"), list):
        return None
    view = []
    for v in data["variants"]:
        if not isinstance(v, dict) or v.get("result") not in RESULTS:
            continue
        lines = []
        for a in v.get("attempts") or []:
            if isinstance(a, dict) and isinstance(a.get("number"), int):
                lines.append(f"Attempt {a['number']}: " + describe(
                    str(a.get("outcome")), a.get("status"), a.get("elapsed_ms") if isinstance(a.get("elapsed_ms"), (int, float)) else 0))
        view.append({"variant": str(v.get("variant", "")), "result": v["result"], "label": LABELS[v["result"]], "lines": lines})
    return view or None


def format_startup(view: list[dict[str, Any]]) -> str:
    out = ["Live startup retry (--retry-live-once):"]
    for v in view:
        name = f" (variant {v['variant']})" if len(view) > 1 else ""
        out.append(f"  {v['label']}{name}")
        out += [f"    {line}" for line in v["lines"]]
    if any(v["result"] == RECOVERED for v in view):
        out.append("  The first failure still counts: the verdict and exit code are the same as without the retry.")
    return "\n".join(out)
