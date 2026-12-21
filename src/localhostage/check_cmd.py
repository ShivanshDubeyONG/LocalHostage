from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError

from localhostage.checks import run_checks
from localhostage.config import Config, ConfigError, load_config
from localhostage.document_status import document_findings
from localhostage.export_cmd import build_export
from localhostage.flow import Flow, FlowError, load_flow
from localhostage.format_text import format_findings
from localhostage.models import Finding, sort_findings
from localhostage.pair import DEFAULT_OUT_DIR, OnPhase, no_phase, run_pair
from localhostage.index_html import write_index
from localhostage.report import build_report, has_serious, new_run_dir, write_report
from localhostage.replay import save_replay
from localhostage.report_html import HTML_FILE, variant_runs, write_html_report
from localhostage.run_scope import browser_errors, build_scope, format_errors, format_scope
from localhostage.startup_recovery import check_view, format_startup, recovery_finding, startup_report, startup_view
from localhostage.run_status import BLOCKED, COMPLETE, INCOMPLETE, check_list, format_checks, run_status, verdict
from localhostage.scanner import ScanError, ScanResult, scan
from localhostage.step_failures import CheckError, shared_failure_message, step_failure_findings


def _flow_path(flow: str, config_path: str) -> Path:
    path = Path(flow)
    if path.is_absolute() or path.exists():
        return path
    beside_config = Path(config_path).parent / path
    return beside_config if beside_config.exists() else path


DEFAULT_TIMEOUT_S = 10.0


def _scan(url: str, timeout_s: float) -> tuple[ScanResult | None, str | None]:
    try:
        return scan(url, timeout_s), None
    except ScanError as e:
        return None, str(e)


def run_pipeline(
    cfg: Config,
    out_dir: str,
    config_path: str = "",
    timeout_s: float = DEFAULT_TIMEOUT_S,
    demo: str | None = None,
    flow: Flow | None = None,
    quick_path: str | None = None,
    retry_live_once: bool = False,
    on_phase: OnPhase = no_phase,
) -> tuple[list[Finding], dict[str, Any], Path]:
    """Run the flow on both sides, run the checks and write a new run folder.

    `flow` is given by Quick Check and retest; otherwise cfg.flow is read.
    The report is written even when a side could not be opened; report["status"] says so.
    """
    if flow is None:
        flow_file = _flow_path(cfg.flow, config_path)
        flow = load_flow(flow_file)
        # store an absolute flow path; runs from before replay.json still need it for retest
        cfg = replace(cfg, flow=str(flow_file.resolve()))
    scan_url = urljoin(cfg.live_url.rstrip("/") + "/", quick_path) if quick_path else cfg.live_url
    if retry_live_once:
        # the browser must make the first live request: a scan first could wake the app and hide the failure
        started = datetime.now()
        target = new_run_dir(out_dir, started)
        pairs = run_pair(cfg, flow, target, int(timeout_s * 1000), retry_live_once=True, on_phase=on_phase)
        on_phase("scan", "")
        scan_result, scan_error = _scan(scan_url, timeout_s)
    else:
        on_phase("scan", "")
        scan_result, scan_error = _scan(scan_url, timeout_s)
        started = datetime.now()
        target = new_run_dir(out_dir, started)
        pairs = run_pair(cfg, flow, target, int(timeout_s * 1000), on_phase=on_phase)
    on_phase("report", "")
    status = run_status(pairs)
    findings = run_checks([check_view(p) for p in status.compared], scan_result, cfg)
    findings += [f for f in (recovery_finding(p) for p in status.compared) if f is not None]
    if not has_serious(findings):
        # a step that failed because of a finding already reported (a 500, say) is not listed twice
        findings = findings + step_failure_findings([p for p in status.compared if not shared_failure_message(p)])
    findings = sort_findings(findings + document_findings(status.compared))
    report = build_report(cfg, findings, pairs, started, demo)
    report.update(
        status=status.state,
        verdict=verdict(status.state, findings),
        problems=status.problems,
        checks=check_list(status.state, scan_url, scan_error),
    )
    report["scope"] = build_scope(flow, pairs, quick_path)
    if retry_live_once:
        report["startup_retry"] = startup_report(pairs)
    if quick_path:
        report["quick_check"] = {"path": quick_path}
    if demo is None:
        save_replay(flow, timeout_s, target, retry_live_once)  # demo retest starts the built-in demo instead
    return findings, report, write_report(report, target)


def exit_code(report: dict[str, Any], findings: list[Finding]) -> int:
    """0 no high/medium finding, 1 high/medium finding, 2 the run could not compare everything."""
    if report.get("status", COMPLETE) != COMPLETE:
        return 2
    return 1 if has_serious(findings) else 0


def print_result(findings: list[Finding], report: dict[str, Any], report_path: Path) -> None:
    state = report.get("status", COMPLETE)
    for problem in report.get("problems", []):
        print(f"error: {problem}", file=sys.stderr)
    if state != COMPLETE:
        print(f"Comparison {state}. The evidence collected so far is in the report listed below. "
              "Fix the problem above and run it again.\n")
    if state == BLOCKED and not findings:
        print("Nothing was compared, so there are no findings.")
    elif state == INCOMPLETE and not findings:
        print("No findings in the part that was compared.")
    else:
        print(format_findings(findings))
    if report.get("scope"):
        print("\n" + format_scope(report["scope"]))
    startup = startup_view(report)
    if startup:
        print("\n" + format_startup(startup))
    print("\n" + format_errors(browser_errors(variant_runs(report, report_path.parent), report["config"].get("masks"))))
    if report.get("checks"):
        print("\n" + format_checks(report["checks"]))
    print(f"\nReport written to {report_path}")
    print(f"HTML report: {report_path.with_name(HTML_FILE)}")


def ci_invalid(code: str, message: str) -> int:
    """--ci for a run that never started. The message is fixed text: the real error can contain URLs or paths."""
    print(json.dumps({"schema_version": 1, "verdict": "blocked", "error": code, "exit_code": 2}))
    print(f"localhostage: {message}", file=sys.stderr)
    return 2


def print_ci(report: dict[str, Any], findings: list[Finding]) -> int:
    """One JSON object on stdout, from the same allowlist as `export`. No raw evidence."""
    code = exit_code(report, findings)
    print(json.dumps({**build_export(report), "exit_code": code}))
    if code == 2:
        print(f"localhostage: the run was {report.get('status')}. Open the private report in the run folder for details.",
              file=sys.stderr)
    return code


def run_config(
    cfg: Config,
    out_dir: str,
    config_path: str = "",
    timeout_s: float = DEFAULT_TIMEOUT_S,
    demo: str | None = None,
    flow: Flow | None = None,
    quick_path: str | None = None,
    ci: bool = False,
    retry_live_once: bool = False,
) -> int:
    """Run the full check for a loaded config; shared by `check`, Quick Check and `demo`."""
    try:
        findings, report, report_path = run_pipeline(cfg, out_dir, config_path, timeout_s, demo, flow, quick_path, retry_live_once)
        write_html_report(report, report_path.parent)
        write_index(report_path.parent.parent)
    except (FlowError, CheckError, OSError) as e:
        if ci:
            return ci_invalid("invalid_run", "the flow or the run folder could not be used. Run without --ci to see why.")
        print(f"error: {e}", file=sys.stderr)
        return 2
    except PlaywrightError as e:
        if ci:
            return ci_invalid("browser_failed", "the browser failed. Run `playwright install chromium` and try again.")
        # not a page problem: the browser itself could not start
        first = (str(e).strip().splitlines() or ["browser error"])[0]
        print(f"error: The browser failed ({first}). Run `playwright install chromium` and try again.", file=sys.stderr)
        return 2
    if ci:
        return print_ci(report, findings)
    print_result(findings, report, report_path)
    return exit_code(report, findings)


def run_check(config_path: str, out_dir: str = DEFAULT_OUT_DIR, timeout_s: float = DEFAULT_TIMEOUT_S,
              ci: bool = False) -> int:
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        if ci:
            return ci_invalid("invalid_config", "the config file could not be used. Run without --ci to see why.")
        print(f"error: {e}", file=sys.stderr)
        return 2
    return run_config(cfg, out_dir, config_path, timeout_s, ci=ci)
