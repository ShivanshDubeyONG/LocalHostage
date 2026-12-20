from __future__ import annotations

import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError

from localhostage.checks import run_checks
from localhostage.config import Config, ConfigError, load_config
from localhostage.document_status import document_findings
from localhostage.flow import Flow, FlowError, load_flow
from localhostage.format_text import format_findings
from localhostage.models import Finding, sort_findings
from localhostage.pair import DEFAULT_OUT_DIR, run_pair
from localhostage.index_html import write_index
from localhostage.report import build_report, has_serious, new_run_dir, write_report
from localhostage.replay import save_replay
from localhostage.report_html import HTML_FILE, write_html_report
from localhostage.scanner import ScanError, scan
from localhostage.step_failures import CheckError, check_first_steps, check_shared_failures, step_failure_findings


def _flow_path(flow: str, config_path: str) -> Path:
    path = Path(flow)
    if path.is_absolute() or path.exists():
        return path
    beside_config = Path(config_path).parent / path
    return beside_config if beside_config.exists() else path


DEFAULT_TIMEOUT_S = 10.0


def run_pipeline(
    cfg: Config,
    out_dir: str,
    config_path: str = "",
    timeout_s: float = DEFAULT_TIMEOUT_S,
    demo: str | None = None,
    flow: Flow | None = None,
) -> tuple[list[Finding], dict[str, Any], Path]:
    """Scan, run the flow on both sides, run the checks and write a new run folder.

    `flow` is given by retest (the flow saved with the old run); otherwise cfg.flow is read.
    """
    if flow is None:
        flow_file = _flow_path(cfg.flow, config_path)
        flow = load_flow(flow_file)
        # store an absolute flow path; runs from before replay.json still need it for retest
        cfg = replace(cfg, flow=str(flow_file.resolve()))
    scan_result = scan(cfg.live_url, timeout_s)
    started = datetime.now()
    target = new_run_dir(out_dir, started)
    pairs = run_pair(cfg, flow, target, int(timeout_s * 1000))
    check_first_steps(pairs)
    check_shared_failures(pairs)
    findings = run_checks(pairs, scan_result, cfg)
    if not has_serious(findings):
        # a step that failed because of a finding already reported (a 500, say) is not listed twice
        findings = findings + step_failure_findings(pairs)
    findings = sort_findings(findings + document_findings(pairs))
    report = build_report(cfg, findings, pairs, started, demo)
    if demo is None:
        save_replay(flow, timeout_s, target)  # demo retest starts the built-in demo instead
    return findings, report, write_report(report, target)


def run_config(
    cfg: Config, out_dir: str, config_path: str = "", timeout_s: float = DEFAULT_TIMEOUT_S, demo: str | None = None
) -> int:
    """Run the full check for a loaded config; shared by `check` and `demo`."""
    try:
        findings, report, report_path = run_pipeline(cfg, out_dir, config_path, timeout_s, demo)
        write_html_report(report, report_path.parent)
        write_index(report_path.parent.parent)
    except (FlowError, ScanError, CheckError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except PlaywrightError as e:
        # not a page problem: the browser itself could not start
        first = (str(e).strip().splitlines() or ["browser error"])[0]
        print(f"error: The browser failed ({first}). Run `playwright install chromium` and try again.", file=sys.stderr)
        return 2
    print(format_findings(findings))
    print(f"\nReport written to {report_path}")
    print(f"HTML report: {report_path.with_name(HTML_FILE)}")
    return 1 if has_serious(findings) else 0


def run_check(config_path: str, out_dir: str = DEFAULT_OUT_DIR, timeout_s: float = DEFAULT_TIMEOUT_S) -> int:
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return run_config(cfg, out_dir, config_path, timeout_s)
