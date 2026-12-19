from __future__ import annotations

import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from localhostage.checks import run_checks
from localhostage.config import Config, ConfigError, load_config
from localhostage.flow import FlowError, load_flow
from localhostage.format_text import format_findings
from localhostage.models import Finding
from localhostage.pair import DEFAULT_OUT_DIR, RunPair, run_pair
from localhostage.index_html import write_index
from localhostage.report import build_report, has_serious, new_run_dir, write_report
from localhostage.report_html import HTML_FILE, write_html_report
from localhostage.scanner import ScanError, scan


class CheckError(Exception):
    pass


def _flow_path(flow: str, config_path: str) -> Path:
    path = Path(flow)
    if path.is_absolute() or path.exists():
        return path
    beside_config = Path(config_path).parent / path
    return beside_config if beside_config.exists() else path


def _check_reachable(pairs: list[RunPair]) -> None:
    # a failure on the very first step (the goto) means the page never loaded
    for pair in pairs:
        for side, run in (("local", pair.local), ("live", pair.live)):
            if run.steps and not run.steps[0].ok:
                raise CheckError(
                    f"Could not open the {side} URL {run.url}: {run.steps[0].error}. "
                    "Check that the server is running and the URL in the config is right."
                )


def run_pipeline(cfg: Config, out_dir: str, config_path: str = "") -> tuple[list[Finding], dict[str, Any], Path]:
    """Scan, run the flow on both sides, run the checks and write a new run folder."""
    flow_file = _flow_path(cfg.flow, config_path)
    flow = load_flow(flow_file)
    # store an absolute flow path so retest works from any folder
    cfg = replace(cfg, flow=str(flow_file.resolve()))
    scan_result = scan(cfg.live_url)
    started = datetime.now()
    target = new_run_dir(out_dir, started)
    pairs = run_pair(cfg, flow, target)
    _check_reachable(pairs)
    findings = run_checks(pairs, scan_result, cfg)
    report = build_report(cfg, findings, pairs, started)
    return findings, report, write_report(report, target)


def run_config(cfg: Config, out_dir: str, config_path: str = "") -> int:
    """Run the full check for a loaded config; shared by `check` and `demo`."""
    try:
        findings, report, report_path = run_pipeline(cfg, out_dir, config_path)
        write_html_report(report, report_path.parent)
        write_index(report_path.parent.parent)
    except (FlowError, ScanError, CheckError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(format_findings(findings))
    print(f"\nReport written to {report_path}")
    print(f"HTML report: {report_path.with_name(HTML_FILE)}")
    return 1 if has_serious(findings) else 0


def run_check(config_path: str, out_dir: str = DEFAULT_OUT_DIR) -> int:
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return run_config(cfg, out_dir, config_path)
