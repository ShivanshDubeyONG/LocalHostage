"""Data for one run's dashboard tabs. It reads report.json, run.json and retest.json; nothing is measured here."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from localhostage.dashboard.check_form import recorded_check
from localhostage.dashboard.evidence_links import link_evidence
from localhostage.dashboard.next_steps import advice
from localhostage.dashboard.run_compare import compare
from localhostage.dashboard.run_data import Result, RunData, run_data
from localhostage.dashboard.run_events import not_compared, same_event
from localhostage.dashboard.run_requests import group_rows, requests_lead, state_label
from localhostage.dashboard.run_result import clean_result, finding_result, is_serious, scope_line
from localhostage.dashboard.run_retest import retest_view
from localhostage.dashboard.run_steps import load_details, steps_view
from localhostage.dashboard.run_stopped import blocked_result, incomplete_result
from localhostage.dashboard.run_words import Code, Phrase, count, query_values, short_route, url_text
from localhostage.export_cmd import ExportError, build_export
from localhostage.report_html import SIDES, load_side, request_rows, sorted_findings
from localhostage.report_view import cited_by, nice_time, row_state
from localhostage.route_name import cut
from localhostage.run_label import checked, host, kind, lead_finding, named, when
from localhostage.run_scope import browser_errors
from localhostage.site_name import project_name
from localhostage.startup_recovery import FAILED_AGAIN, RECOVERED, startup_view

TABS = [("overview", "Overview"), ("requests", "Requests"), ("steps", "Steps & Console"), ("retest", "Retest")]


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
            row["text"], row["query"] = _asked(row, runs)
        groups = group_rows(rows)
        title, facts = requests_lead(groups)
        variants.append({"name": name, "runs": runs, "rows": rows, **groups, "title": title, "facts": facts})
    return variants


def _asked(row: dict[str, Any], runs: dict[str, Any]) -> tuple[str, str]:
    """('/api/search', 'q=rice') for a request: the short route, and its query because two requests can differ in nothing else."""
    side = "live" if row["live"] else "local"
    url = row[side].url
    return url_text(url, runs[side].url), cut(urlsplit(url).query, 60)


def _says_more(comparison: list[dict[str, Any]], planned: int) -> bool:
    """False when the table would only repeat 'Local 200 · Live 200': one page, opened on both sides, nothing logged."""
    cells = [c for g in comparison for r in g["rows"] for c in r["cells"].values()]
    return planned != 1 or len(comparison) != 1 or any(c["state"] != "ok" or c["note"] for c in cells)


def _summary_ok(report: dict[str, Any]) -> bool:
    try:
        build_export(report)
    except ExportError:
        return False
    return True


def _title(report: dict[str, Any]) -> Phrase:
    """The route without its query, or the name of the flow or demo."""
    if kind(report) != "route":
        what = named(report)[0]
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
        return finding_result(lead_finding(findings), data)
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
    sides = [{"side": side, "retried": side == "live" and len(variant["runs"]["live"].attempts) > 1, **load_details(variant["runs"][side], s)}
             for side, s in loads.items() if s]
    return {"sides": sides, "query": query_values(asked)} if sides else None


def _others(findings: list[dict[str, Any]], result: Result, data: RunData) -> list[dict[str, Any]]:
    """Every finding the page does not lead with. One that is the same event as the lead says so instead of giving its own advice."""
    lead = result.finding
    others = []
    for f in findings:
        if f is not lead:
            same = same_event(f, lead, data.runs(lead)["live"]) if lead else ""
            others.append({"finding": f, "note": same or not_compared(f, data.runs(f)["local"]), "look": () if same else advice(f, data).look})
    return others


def run_context(report: dict[str, Any], run_dir: Path, tab: str) -> dict[str, Any]:
    findings = sorted_findings(report.get("findings", []))
    variants = _variants(report, run_dir)
    for f in findings:
        link_evidence(f, variants)
    scope = report.get("scope") if isinstance(report.get("scope"), dict) else None
    startup = startup_view(report)
    data = run_data(report, variants, scope, startup)
    result = _result(findings, data, scope)
    masks = report["config"].get("masks") or []
    errors = browser_errors([(v["name"], v["runs"]["local"], v["runs"]["live"]) for v in variants], masks)
    steps = [steps_view(v, run_dir.name, data.planned, masks) for v in variants]
    comparison = compare(data, result, findings, errors)
    live = host(report["config"].get("live_url")).rsplit("@", 1)[-1]
    return {
        "tab": tab,
        "tabs": TABS,
        "run_name": run_dir.name,
        "report": report,
        "run_state": report.get("status", "complete"),
        "findings": findings,
        "title": _title(report),
        "project": "" if kind(report) == "demo" else project_name(live),
        "about": _about(report, variants),
        "result": result,
        "loads": _page_loads(result, variants),
        "comparison": comparison,
        "compare_shown": report.get("verdict") != "pass" or _says_more(comparison, data.planned),
        "others": _others(findings, result, data),
        "targets": [(side, str(report["config"].get(f"{side}_url") or "")) for side in SIDES],
        "reusable": recorded_check(report) is not None,
        "scope": scope,
        "covered": scope_line(scope, variants, report.get("verdict") == "pass"),
        "hosts": [("local", host(report["config"].get("local_url")).rsplit("@", 1)[-1]), ("live", live)],
        "startup": startup,
        "retries": [v for v in startup or [] if v["result"] in (RECOVERED, FAILED_AGAIN)],
        "created": nice_time(report.get("created", "")),
        "day": ", ".join(p for p in when(report.get("created", "")) if p),
        "demo": isinstance(report.get("demo"), dict) and bool(report["demo"].get("broken")),
        "variants": variants,
        "steps": sorted(steps, key=lambda s: (not s["failed"], s["name"] not in (result.variants or [s["name"]]))),
        "retest": retest_view(run_dir),
        "summary_ok": _summary_ok(report),
        "tab_counts": {
            "requests": sum(len(v["flagged"]) for v in variants),
            "steps": sum(s["to_look_at"] for s in steps),
        },
    }
