"""How much of local and live a run was able to compare, and which checks ran.

complete    every variant ran far enough on both sides to compare
incomplete  some steps or variants could not be compared (a step failed on both sides)
blocked     no variant could be compared because a side never loaded

A blocked or incomplete run still saves its evidence, but it is never shown as a pass.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from localhostage.models import Finding
from localhostage.pair import RunPair
from localhostage.report import has_serious
from localhostage.startup_recovery import recovery_problem
from localhostage.step_failures import blocked_sides, shared_failure_message

COMPLETE, INCOMPLETE, BLOCKED = "complete", "incomplete", "blocked"


@dataclass
class RunStatus:
    state: str
    problems: list[str] = field(default_factory=list)
    compared: list[RunPair] = field(default_factory=list)


def run_status(pairs: list[RunPair]) -> RunStatus:
    problems: list[str] = []
    compared: list[RunPair] = []
    blocked = False
    named: set[str] = set()
    for pair in pairs:
        sides = blocked_sides(pair)
        if sides:
            blocked = True
            # every variant opens the same URL first; name each side once, with its first error
            problems += [m for side, m in sides if side not in named]
            named.update(side for side, _ in sides)
            continue
        shared = shared_failure_message(pair)
        if shared:
            problems.append(shared)
        retried = recovery_problem(pair)
        if retried:
            problems.append(retried)
        # a pair with a step that failed on both sides is still compared up to that step
        compared.append(pair)
    if blocked and not compared:
        return RunStatus(BLOCKED, problems, compared)
    return RunStatus(INCOMPLETE if problems else COMPLETE, problems, compared)


def verdict(state: str, findings: list[Finding]) -> str:
    if state != COMPLETE:
        return state
    return "fail" if has_serious(findings) else "pass"


def check_list(state: str, scan_url: str, scan_error: str | None) -> list[dict[str, Any]]:
    """What ran, for the report and the CLI. The static scan is extra evidence and never blocks a run."""
    browser = {
        COMPLETE: ("ran", "Opened the flow in Chromium on both sides."),
        INCOMPLETE: ("incomplete", "Part of the flow could not be compared; see the problems listed."),
        BLOCKED: ("blocked", "At least one side never loaded, so nothing was compared."),
    }[state]
    scan = ("skipped", scan_error) if scan_error else ("ran", f"Fetched {scan_url} and its scripts.")
    return [
        {"name": "browser comparison", "state": browser[0], "detail": browser[1]},
        {"name": "static scan", "state": scan[0], "detail": scan[1]},
    ]


def format_checks(checks: list[dict[str, Any]]) -> str:
    return "Checks: " + "; ".join(f"{c['name']} {c['state']}" + (f" ({c['detail']})" if c["state"] == "skipped" else "")
                                  for c in checks)
