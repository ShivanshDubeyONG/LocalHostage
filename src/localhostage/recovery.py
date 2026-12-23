"""Retest: a document HTTP error that is gone counts as fixed only if the rerun shows the page loading.

A missing finding can also mean the rerun never got to that navigation (an earlier step
failed) or landed somewhere else (a redirect), so for these checks "gone" is not enough.
Other check families keep the plain fixed / still present / new diff.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from localhostage.bundle_refs import names_address
from localhostage.pair import run_dir as side_dir
from localhostage.runner import Run, load_run

DOCUMENT_CHECKS = {"document_http_error", "document_http_error_both"}
SCAN_CHECKS = {"localhost_in_bundle", "unexpected_api_host"}
NOT_VERIFIED = "not verified"

Diff = dict[str, list[dict[str, Any]]]


def document_identity(finding: dict[str, Any]) -> tuple[str, int] | None:
    """(variant, 0-based step) from a document finding's evidence; None for other checks or old reports."""
    if finding.get("check_id") not in DOCUMENT_CHECKS:
        return None
    for e in finding.get("evidence", []):
        if e.get("variant") and isinstance(e.get("step_index"), int):
            return e["variant"], e["step_index"]
    return None


def _side_problem(side: str, old_url: str, run: Run, index: int) -> str | None:
    n = index + 1
    step = next((s for s in run.steps if s.index == index), None)
    if step is None:
        failed = next((s for s in run.steps if not s.ok), None)
        if failed is not None:
            return f"{side} stopped at step {failed.index + 1} ({failed.kind}) before reaching step {n}: {failed.error}"
        return f"{side} never reached step {n}"
    if step.kind != "goto":
        return f"step {n} on {side} is now a {step.kind}, not the goto that failed"
    if step.status is None:
        return f"{side} step {n} got no HTTP status: {step.error or 'none was recorded'}"
    if not 200 <= step.status < 300:
        return f"{side} step {n} returned HTTP {step.status}"
    if step.final_url != old_url:
        return f"{side} step {n} ended at {step.final_url}, not at {old_url} as before"
    return None


def recovery_problems(finding: dict[str, Any], new_run_dir: str | Path, replayed: bool) -> list[str]:
    """Why a vanished document finding cannot be called fixed; empty when the rerun proves it."""
    if not replayed:
        return ["the old run has no saved flow (replay.json), so this retest may not have repeated the same navigation"]
    identity = document_identity(finding)
    if identity is None:
        return ["the old finding does not record its variant and step (it was made by an older LocalHostage)"]
    variant, index = identity
    problems = []
    for side in ("local", "live"):
        old_url = next((e.get("ref", "") for e in finding.get("evidence", []) if e.get("side") == side), "")
        try:
            run = load_run(side_dir(new_run_dir, variant, side))
        except ValueError:
            problems.append(f"variant '{variant}' has no {side} run this time")
            continue
        problem = _side_problem(side, old_url, run, index)
        if problem:
            problems.append(problem)
    return problems


def scan_problem(finding: dict[str, Any], report: dict[str, Any]) -> str:
    """Why a vanished finding of the static scan cannot be called fixed; '' when it can."""
    if finding.get("check_id") not in SCAN_CHECKS:
        return ""
    scan = next((c for c in report.get("checks", []) if c.get("name") == "static scan"), {})
    if scan.get("state") == "skipped":
        return f"the static scan did not run this time: {scan.get('detail')}"
    if finding["check_id"] == "localhost_in_bundle" and not any(names_address(str(e.get("detail", ""))) for e in finding.get("evidence", [])):
        return "the older scan counted any mention of localhost. The code it quoted has no localhost URL, so there was nothing to fix"
    return ""


def verify_scanned(diff: Diff, report: dict[str, Any]) -> Diff:
    why = [(f, scan_problem(f, report)) for f in diff["fixed"]]
    moved = [{**f, "reason": reason} for f, reason in why if reason]
    return {**diff, "fixed": [f for f, reason in why if not reason], NOT_VERIFIED: diff.get(NOT_VERIFIED, []) + moved}


def verify_fixed(diff: Diff, new_run_dir: str | Path, replayed: bool) -> Diff:
    """Move document findings that only disappeared from "fixed" to "not verified", with the reason."""
    fixed, unverified = [], []
    for f in diff["fixed"]:
        problems = recovery_problems(f, new_run_dir, replayed) if f.get("check_id") in DOCUMENT_CHECKS else []
        if problems:
            unverified.append({**f, "reason": "; ".join(problems)})
        else:
            fixed.append(f)
    rest = {k: v for k, v in diff.items() if k != "fixed"}
    return {"fixed": fixed, NOT_VERIFIED: unverified, **rest}
