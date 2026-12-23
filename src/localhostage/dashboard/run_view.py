"""Data for one run's dashboard tabs. It reads report.json, run.json and retest.json; nothing is measured here."""
from __future__ import annotations

import json
from itertools import zip_longest
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

from localhostage.dashboard.check_form import recorded_check
from localhostage.dashboard.evidence_links import link_evidence, step_anchor
from localhostage.dashboard.run_compare import compare
from localhostage.dashboard.run_requests import group_rows, state_label
from localhostage.dashboard.run_result import Result, RunData, clean_result, finding_result, is_serious, run_data
from localhostage.dashboard.run_stopped import blocked_result, incomplete_result
from localhostage.dashboard.run_words import Code, Phrase, count, query_values, short_route
from localhostage.export_cmd import ExportError, build_export
from localhostage.recovery import NOT_VERIFIED
from localhostage.report_html import SIDES, load_side, request_rows, sorted_findings
from localhostage.report_view import cited_by, nice_time, row_state
from localhostage.retest import RETEST_FILE
from localhostage.run_label import checked, describe, kind
from localhostage.run_scope import browser_errors
from localhostage.runner import Run
from localhostage.startup_recovery import FAILED_AGAIN, RECOVERED, startup_view

TABS = [("overview", "Overview"), ("requests", "Requests"), ("steps", "Steps & Console"), ("retest", "Retest")]
# Retest groups, the ones that still need work first. Only the groups a retest.json has are shown.
RETEST_ORDER = ["still present", "new", NOT_VERIFIED, "fixed"]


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
            row["label"] = state_label(row)
        variants.append({"name": name, "runs": runs, "rows": rows, **group_rows(rows),
                         "summary": {s: entry[s] for s in SIDES}})
    return variants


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


def _title(report: dict[str, Any]) -> Phrase:
    """The route without its query, or the name History gives the flow or demo."""
    if kind(report) != "route":
        what = describe(report)[0]
        return (Code(what),) if what.startswith("/") else (what,)
    what = checked(report)
    return (Code("/"), " (front page)") if short_route(what) == "/" else (Code(short_route(what)),)


def _about(report: dict[str, Any], variants: list[dict[str, Any]]) -> str:
    """What kind of run it was. The query values themselves are in the evidence."""
    of = kind(report)
    if of == "route":
        values = len(query_values(str(report["quick_check"]["path"])))
        return "Quick Check" + (f" with {count(values, 'query value')}" if values else "")
    return ("Built-in demo" if of == "demo" else "Flow") + (f" with {len(variants)} variants" if len(variants) > 1 else "")


def _result(findings: list[dict[str, Any]], data: RunData, scope: dict[str, Any] | None) -> Result:
    status = data.report.get("status", "complete")
    if status == "blocked":
        return blocked_result(data)
    if status == "incomplete":
        return incomplete_result(data)
    if findings and is_serious(findings[0]):
        return finding_result(findings[0], data)
    return clean_result(findings, data, scope)


def _page_loads(result: Result, variants: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The page load the result is about, with what a server log can be searched for: full URL, time and request id."""
    named = result.finding["variants"] if result.finding else result.variants
    variant = next((v for v in variants if v["name"] in named), variants[0] if variants else None)
    if variant is None:
        return None
    cited = [e["step_index"] for e in result.finding["evidence"] if isinstance(e.get("step_index"), int)] if result.finding else []
    loads = {}
    for side, run in variant["runs"].items():
        gotos = [s for s in run.steps if s.kind == "goto"] if run else []
        loads[side] = next((s for s in gotos if s.index in cited), gotos[-1] if gotos else None)
    asked = next((s.args.get("value", "") for s in loads.values() if s), "")
    sides = [{"side": side, "retried": side == "live" and len(variant["runs"]["live"].attempts) > 1, "url": s.final_url or urljoin(variant["runs"][side].url.rstrip("/") + "/", s.args.get("value", "")),
              "status": s.status, "error": s.error if s.status is None else "", "request_id": s.request_id,
              "responded": s.responded_at.replace("T", " ").removesuffix("Z") + " UTC" if s.responded_at else "", "redirects": s.redirects}
             for side, s in loads.items() if s]
    return {"sides": sides, "query": query_values(asked)} if sides else None


def run_context(report: dict[str, Any], run_dir: Path, tab: str) -> dict[str, Any]:
    findings = sorted_findings(report.get("findings", []))
    variants = _variants(report, run_dir)
    for f in findings:
        link_evidence(f, variants)
    scope = report.get("scope") if isinstance(report.get("scope"), dict) else None
    startup = startup_view(report)
    data = run_data(report, variants, scope, startup)
    result = _result(findings, data, scope)
    errors = browser_errors([(v["name"], v["runs"]["local"], v["runs"]["live"]) for v in variants], report["config"].get("masks"))
    steps = [_steps(v, run_dir.name) for v in variants]
    return {
        "tab": tab,
        "tabs": TABS,
        "run_name": run_dir.name,
        "report": report,
        "run_state": report.get("status", "complete"),
        "findings": findings,
        "title": _title(report),
        "about": _about(report, variants),
        "result": result,
        "loads": _page_loads(result, variants),
        "comparison": compare(data, result, findings, errors),
        "others": [f for f in findings if f is not result.finding],
        "targets": [(side, str(report["config"].get(f"{side}_url") or "")) for side in SIDES],
        "reusable": recorded_check(report) is not None,
        "scope": scope,
        "startup": startup,
        "retries": [v for v in startup or [] if v["result"] in (RECOVERED, FAILED_AGAIN)],
        "created": nice_time(report.get("created", "")),
        "demo": isinstance(report.get("demo"), dict) and bool(report["demo"].get("broken")),
        "variants": variants,
        "steps": steps,
        "step_anchor": step_anchor,
        "retest": _retest(run_dir),
        "summary_ok": _summary_ok(report),
        "tab_counts": {
            "requests": sum(len(v["flagged"]) for v in variants),
            "steps": sum(len(s["failed"]) for s in steps),
        },
    }
