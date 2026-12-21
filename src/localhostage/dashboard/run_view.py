"""Data for one run's dashboard tabs. It reads report.json, run.json and retest.json; nothing is measured here."""
from __future__ import annotations

import json
from itertools import zip_longest
from pathlib import Path
from typing import Any
from urllib.parse import quote

from localhostage.dashboard.run_lanes import lanes_for
from localhostage.dashboard.run_trace import compare_rows, request_lanes, split_rows, step_lanes
from localhostage.export_cmd import ExportError, build_export
from localhostage.recovery import NOT_VERIFIED
from localhostage.report_html import SIDES, load_side, request_rows, sorted_findings, variant_runs
from localhostage.run_scope import browser_errors
from localhostage.startup_recovery import RECOVERED, startup_view
from localhostage.report_view import cited_by, headline, report_scope, nice_time, row_state
from localhostage.retest import RETEST_FILE
from localhostage.runner import Run

TABS = [("overview", "Overview"), ("requests", "Requests"), ("steps", "Steps & Console"), ("retest", "Retest")]
# Retest groups, the ones that still need work first. Only the groups a retest.json has are shown.
RETEST_ORDER = ["still present", "new", NOT_VERIFIED, "fixed"]


def step_anchor(variant: str, side: str, index: int) -> str:
    return f"step-{variant}-{side}-{index}"


def _variants(report: dict[str, Any], run_dir: Path) -> list[dict[str, Any]]:
    refs = cited_by(report.get("findings", []))
    variants = []
    for entry in report.get("runs", []):
        name = entry["variant"]
        runs = {side: load_side(run_dir, name, side) for side in SIDES}
        rows = request_rows(runs["local"], runs["live"])
        for i, row in enumerate(rows):
            row["state"], row["cited"] = row_state(row, refs)
            row["anchor"] = f"req-{name}-{i}"
        look, matched = split_rows(rows)
        variants.append({"name": name, "runs": runs, "rows": rows, "look": look, "matched": matched,
                         "summary": {s: entry[s] for s in SIDES}})
    return variants


def _request_anchors(variants: list[dict[str, Any]]) -> dict[str, str]:
    anchors: dict[str, str] = {}
    for v in variants:
        for row in v["rows"]:
            for side in SIDES:
                if row[side] is not None:
                    anchors.setdefault(row[side].url.rstrip("/"), row["anchor"])
    return anchors


def _evidence_links(finding: dict[str, Any], anchors: dict[str, str], variants: list[dict[str, Any]]) -> None:
    """Add a link to the request row or the step each piece of evidence points at."""
    first_variant = variants[0]["name"] if variants else ""
    for e in finding.get("evidence", []):
        if isinstance(e.get("step_index"), int):
            e["link"] = f"steps#{step_anchor(e.get('variant') or first_variant, e.get('side', 'live'), e['step_index'])}"
            e["link_text"] = f"step {e['step_index'] + 1} on {e.get('side', 'live')}"
        elif e.get("kind") == "console":  # a page or console error: the evidence is the side's console card
            side = e.get("side", "live")
            e["link"] = f"steps#console-{e.get('variant') or first_variant}-{side}"
            e["link_text"] = f"{side} console errors"
        elif e.get("ref", "").rstrip("/") in anchors:  # a page URL is often cited without its trailing slash
            e["link"] = f"requests#{anchors[e['ref'].rstrip('/')]}"
            e["link_text"] = "request"


def _first_goto(run: Run | None) -> dict[str, Any]:
    if run is None:
        return {"missing": True}
    goto = next((s for s in run.steps if s.kind == "goto"), None)
    failed = next((s for s in run.steps if not s.ok), None)
    return {
        "missing": False,
        "url": run.url,
        "status": goto.status if goto else None,
        "final_url": goto.final_url if goto else "",
        "redirects": goto.redirects if goto else [],
        "failed": f"step {failed.index + 1} ({failed.kind}): {failed.error}" if failed else "",
        "requests": len(run.requests),
        "errors": sum(1 for c in run.console if c.type == "error") + len(run.page_errors),
    }


def next_action(report: dict[str, Any], findings: list[dict[str, Any]], run_name: str) -> str:
    status = report.get("status", "complete")
    if status == "blocked":
        return "Start the server that could not be opened (or fix its URL), then run the check again."
    if status == "incomplete" and any(v["result"] == RECOVERED for v in startup_view(report) or []):
        return "The live page only loaded on retry. Read the live server log for the first request, then run the check again."
    if status == "incomplete":
        return "A step failed on both sides, so the flow itself is probably wrong. Fix the selector or step, then run again."
    if findings and findings[0].get("severity") in ("high", "medium"):
        return findings[0].get("suggested_fix") or "Open the evidence below."
    return (f"Nothing serious differs here. To keep checking the interaction you care about, save it as a flow: "
            f"localhostage save-flow --from-run runs/{run_name}")


def _shots(run: Run | None, run_name: str, variant: str, side: str) -> list[dict[str, str]]:
    if run is None:
        return []
    return [{"name": n, "src": f"/runs/{quote(run_name)}/{quote(variant)}/{side}/{quote(f)}"}
            for n, f in run.screenshots.items()]


def _steps(variant: dict[str, Any], run_name: str) -> dict[str, Any]:
    local, live = variant["runs"]["local"], variant["runs"]["live"]
    pairs = list(zip_longest(local.steps if local else [], live.steps if live else []))
    sides = {}
    for side in SIDES:
        run = variant["runs"][side]
        sides[side] = {
            "console": [c for c in run.console if c.type in ("error", "warning")] if run else [],
            "page_errors": run.page_errors if run else [],
            "shots": _shots(run, run_name, variant["name"], side),
        }
    failed = [{"side": side, "step": s, "anchor": step_anchor(variant["name"], side, s.index)}
              for side in SIDES if variant["runs"][side] for s in variant["runs"][side].steps if not s.ok]
    return {"name": variant["name"], "pairs": pairs, "sides": sides, "failed": failed}


def _retest(run_dir: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((run_dir / RETEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("diff"), dict):
        return None
    diff = data["diff"]
    keys = [k for k in RETEST_ORDER if k in diff] + [k for k in diff if k not in RETEST_ORDER]
    return {**data, "groups": [(k, diff[k] if isinstance(diff[k], list) else []) for k in keys]}


def _summary_ok(report: dict[str, Any]) -> bool:
    try:
        build_export(report)
    except ExportError:
        return False
    return True


def _overview_trace(v: dict[str, Any], env: dict[str, Any], compared: bool) -> dict[str, Any]:
    return {
        "name": v["name"],
        "steps": step_lanes(v["name"], v["runs"], step_anchor),
        "requests": request_lanes(v["rows"]),
        "total": len(v["rows"]),
        "look": len(v["look"]),
        "compare": compare_rows(env, v["runs"], compared),
        "compared": compared,
    }


def _lanes(variants: list[dict[str, Any]], findings: list[dict[str, Any]], startup: list[dict[str, Any]] | None,
           scope: dict[str, Any] | None) -> list[dict[str, Any]]:
    first = variants[0]["name"] if variants else ""
    attempts = {v["variant"]: v["lines"] for v in startup or [] if v["result"] in (RECOVERED, "failed_again")}
    planned = scope.get("planned_steps") if scope and isinstance(scope.get("planned_steps"), int) else 0
    return [lanes_for(v, findings, first, step_anchor, attempts.get(v["name"]), planned) for v in variants]


def run_context(report: dict[str, Any], run_dir: Path, tab: str) -> dict[str, Any]:
    findings = sorted_findings(report.get("findings", []))
    variants = _variants(report, run_dir)
    anchors = _request_anchors(variants)
    for f in findings:
        _evidence_links(f, anchors, variants)
    demo = report.get("demo") if isinstance(report.get("demo"), dict) else {}
    environments = [{"name": v["name"], **{s: _first_goto(v["runs"][s]) for s in SIDES}} for v in variants]
    steps = [_steps(v, run_dir.name) for v in variants]
    return {
        "tab": tab,
        "tabs": TABS,
        "run_name": run_dir.name,
        "report": report,
        "run_state": report.get("status", "complete"),
        "findings": findings,
        "strongest": findings[0] if findings else None,
        "headline": headline(findings, str(report.get("status", "complete")), report_scope(report)),
        "scope": report.get("scope") if isinstance(report.get("scope"), dict) else None,
        "startup": startup_view(report),
        "browser_errors": browser_errors(variant_runs(report, run_dir), (report.get("config") or {}).get("masks")),
        "created": nice_time(report.get("created", "")),
        "demo": demo.get("broken", ""),
        "environments": environments,
        "traces": [_overview_trace(v, env, report.get("status") != "blocked") for v, env in zip(variants, environments)],
        "lanes": _lanes(variants, findings, startup_view(report), report_scope(report)),
        "next_action": next_action(report, findings, run_dir.name),
        "variants": variants,
        "steps": steps,
        "step_anchor": step_anchor,
        "retest": _retest(run_dir),
        "summary_ok": _summary_ok(report),
        "tab_counts": {
            "requests": sum(len(v["look"]) for v in variants),
            "steps": sum(len(s["failed"]) for s in steps),
        },
    }
