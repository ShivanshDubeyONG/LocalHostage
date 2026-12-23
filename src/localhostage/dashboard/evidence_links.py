"""Which variant a finding is about, and links from its evidence to the step, request or console it was recorded in."""
from __future__ import annotations

from typing import Any

from localhostage.dashboard.run_requests import failed_request
from localhostage.runner import Run, StepResult


def step_anchor(variant: str, side: str, index: int) -> str:
    return f"step-{variant}-{side}-{index}"


def failed_step(run: Run | None) -> StepResult | None:
    return next((s for s in run.steps if not s.ok), None) if run else None


def request_row(variant: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any] | None:
    """The row of the Requests tab a piece of evidence cites. A failed one wins, because a retry asks for the same URL again."""
    side, ref = evidence.get("side", "live"), str(evidence.get("ref", "")).rstrip("/")
    if evidence.get("kind") != "request" or not ref:
        return None
    rows = [r for r in variant["rows"] if r[side] is not None and r[side].url.rstrip("/") == ref]
    return next((r for r in rows if failed_request(r[side])), rows[0] if rows else None)


def _recorded(variant: dict[str, Any], evidence: dict[str, Any]) -> bool:
    if evidence.get("kind") == "console":
        run = variant["runs"].get(evidence.get("side", "live"))
        logged = [*run.page_errors, *(c.text for c in run.console)] if run else []
        return any(text[:500] == evidence.get("detail") for text in logged)
    return request_row(variant, evidence) is not None


def finding_variants(finding: dict[str, Any], variants: list[dict[str, Any]]) -> list[str]:
    """The variants a finding names, or else the ones that recorded what it cites. Empty when nothing says which."""
    names = [v["name"] for v in variants]
    if len(names) < 2:
        return names
    evidence, summary = finding.get("evidence", []), str(finding.get("summary", ""))
    said = [n for n in names if any(e.get("variant") == n for e in evidence)]
    said = said or [n for n in names if summary.startswith((f"Variant '{n}':", f"Variant {n}:"))]
    said = said or [n for n in names if any(str(e.get("detail", "")).startswith(f"variant {n}: ") for e in evidence)]
    return said or [v["name"] for v in variants if any(_recorded(v, e) for e in evidence)]


def link_evidence(finding: dict[str, Any], variants: list[dict[str, Any]]) -> None:
    """Set finding['variants'], and a link on each piece of evidence that was recorded somewhere on the other tabs."""
    finding["variants"] = finding_variants(finding, variants)
    about = [v for v in variants if v["name"] in finding["variants"]]
    for e in finding.get("evidence", []):
        side = e.get("side", "live")
        where = [v for v in about if v["name"] == e.get("variant")] or [v for v in about if _recorded(v, e)] or about[:1]
        if not where:
            continue
        name, step = where[0]["name"], e.get("step_index")
        if finding.get("check_id") == "flow_step_failed" and (failed := failed_step(where[0]["runs"].get(side))):
            step = failed.index
        if isinstance(step, int):
            e.update(link=f"steps#{step_anchor(name, side, step)}", link_text=f"step {step + 1} on {side}")
        elif e.get("kind") == "console":
            e.update(link=f"steps#console-{name}-{side}", link_text=f"{side} console errors")
        elif row := request_row(where[0], e):
            e.update(link=f"requests#{row['anchor']}", link_text="request")
