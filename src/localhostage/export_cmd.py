"""`localhostage export`: a summary of a run that is safe to share.

The output is built from an allowlist. Every value is checked against a fixed set or
is a number, so text from the page, the config or the report never reaches stdout.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from localhostage.models import Severity
from localhostage.runs import RunsError, load_report

SCHEMA_VERSION = 1
VERDICTS = ("pass", "fail", "blocked", "incomplete")
CHECK_STATES = ("ran", "skipped", "incomplete", "blocked")
CHECK_NAMES = ("browser comparison", "static scan")
SEVERITIES = tuple(s.value for s in Severity)
# keep in step with the check_id literals in src/localhostage; tests/test_export.py compares them
KNOWN_CHECK_IDS = frozenset({
    "check_crashed", "console_error_live", "cors_blocked", "document_http_error",
    "document_http_error_both", "document_status_differs", "fallback_signal", "flow_step_failed",
    "http_error_status", "localhost_in_bundle", "mixed_content", "output_differs_from_local",
    "page_error_live", "redirect_differs", "request_failed", "resource_failed_live",
    "same_output_for_different_inputs", "slow_response", "undefined_in_url", "unexpected_api_host",
    "wrong_api_host", "live_first_load_failed", "live_requests_localhost",
})
UNKNOWN_CHECK = "unknown"
RUN_COUNTS = ("steps", "requests", "console_messages", "page_errors")
SIDES = ("local", "live")
# keep in step with startup_recovery.RESULTS and startup_retry outcomes
STARTUP_RESULTS = ("recovered", "failed_again", "not_needed", "not_retried")
ATTEMPT_OUTCOMES = ("ok", "http_error", "timeout", "error")
MAX_ELAPSED_MS = 3_600_000


class ExportError(Exception):
    pass


def _count(value: Any) -> int | None:
    # bool is an int subclass; true/false must not become 1/0
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _http_status(value: Any) -> int | None:
    n = _count(value)
    return n if n is not None and 100 <= n <= 599 else None


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [d for d in value if isinstance(d, dict)] if isinstance(value, list) else []


def _coverage(scope: Any) -> dict[str, Any] | None:
    if not isinstance(scope, dict):
        return None  # reports from before the scope existed
    routes = scope.get("routes")
    return {
        "kind": _choice(scope.get("kind"), ("quick", "flow")),
        # the report lists the route paths; only how many there are is exported
        "routes": len(routes) if isinstance(routes, list) else None,
        "interactions": _count(scope.get("interactions")),
        "variants": _count(scope.get("variants")),
        "planned_steps": _count(scope.get("planned_steps")),
    }


def _checks(report: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in _dicts(report.get("checks")):
        name, state = _choice(c.get("name"), CHECK_NAMES), _choice(c.get("state"), CHECK_STATES)
        if name and state:
            out.append({"name": name, "state": state})
    return out


def _http_statuses(finding: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for e in _dicts(finding.get("evidence")):
        side, status = _choice(e.get("side"), SIDES), _http_status(e.get("status"))
        if side and status is not None:
            out.append({"side": side, "status": status})
    return out


def _findings(report: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for f in _dicts(report.get("findings")):
        check_id = f.get("check_id")
        out.append({
            "check_id": check_id if isinstance(check_id, str) and check_id in KNOWN_CHECK_IDS else UNKNOWN_CHECK,
            "severity": _choice(f.get("severity"), SEVERITIES),
            "http_statuses": _http_statuses(f),
        })
    return out


def _run_side(side: Any) -> dict[str, Any] | None:
    if not isinstance(side, dict):
        return None
    out: dict[str, Any] = {"ok": side["ok"] if isinstance(side.get("ok"), bool) else None}
    out.update({key: _count(side.get(key)) for key in RUN_COUNTS})
    return out


def _runs(report: dict[str, Any]) -> list[dict[str, Any]]:
    # the variant name is free text from the flow, so variants are identified by position only
    return [{side: _run_side(r.get(side)) for side in SIDES} for r in _dicts(report.get("runs"))]


def _ms(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), 1) if 0 <= value <= MAX_ELAPSED_MS else None  # NaN and inf fail the comparison


def _attempts(value: Any) -> list[dict[str, Any]]:
    out = []
    for a in _dicts(value)[:2]:  # the retry is one extra try, so there are at most two
        number = _count(a.get("number"))
        if number in (1, 2):
            out.append({"number": number, "outcome": _choice(a.get("outcome"), ATTEMPT_OUTCOMES),
                        "status": _http_status(a.get("status")), "elapsed_ms": _ms(a.get("elapsed_ms"))})
    return out


def _startup_retry(report: dict[str, Any]) -> dict[str, Any] | None:
    data = report.get("startup_retry")
    if not isinstance(data, dict) or data.get("enabled") is not True:
        return None  # older runs, and runs made without --retry-live-once
    # variants are listed by position, like runs: their names are free text
    return {"enabled": True, "variants": [
        {"result": _choice(v.get("result"), STARTUP_RESULTS), "attempts": _attempts(v.get("attempts"))}
        for v in _dicts(data.get("variants"))
    ]}


def _verdict(report: dict[str, Any]) -> str:
    verdict = _choice(report.get("verdict"), VERDICTS)
    if verdict is None:
        raise ExportError("The report has no known verdict (pass, fail, blocked or incomplete). Run `localhostage check` again.")
    return verdict


def build_export(report: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "verdict": _verdict(report),
        "coverage": _coverage(report.get("scope")),
        "check_states": _checks(report),
        "findings": _findings(report),
        "runs": _runs(report),
    }
    startup = _startup_retry(report)
    if startup is not None:
        out["startup_retry"] = startup
    return out


def run_export(run_dir: str | Path, fmt: str = "json") -> int:
    """0 the summary was written to stdout, 2 the run folder could not be read or exported."""
    try:
        text = json.dumps(build_export(load_report(run_dir)), indent=2)
    except (RunsError, ExportError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(text)
    return 0
