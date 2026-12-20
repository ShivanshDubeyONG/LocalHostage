from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from localhostage.check_cmd import DEFAULT_TIMEOUT_S, CheckError, run_pipeline
from localhostage.config import ConfigError, config_from_dict
from localhostage.demo import rerun_demo, unknown_name_message, valid_name
from localhostage.flow import FlowError
from localhostage.index_html import write_index
from localhostage.replay import REPLAY_FILE, load_replay
from localhostage.report import has_serious
from localhostage.report_html import HTML_FILE, write_html_report
from localhostage.runs import RunsError, list_run_dirs, load_report
from localhostage.scanner import ScanError

Key = tuple[str, tuple[str, ...]]


def finding_key(f: dict[str, Any], ignore_ports: bool = False) -> Key:
    """check_id plus the urls/files in its evidence.

    Evidence text is left out on purpose: it holds timings and output text that change between runs.
    ignore_ports is for demo runs, where the servers get new random ports every time.
    """
    refs = {e.get("ref", "") for e in f.get("evidence", []) if e.get("ref")}
    if ignore_ports:
        refs = {re.sub(r"(?<=://)([^/:?#]+):\d+", r"\1:PORT", r) for r in refs}
    return (f["check_id"], tuple(sorted(refs)))


def diff_findings(
    before: list[dict[str, Any]], after: list[dict[str, Any]], ignore_ports: bool = False
) -> dict[str, list[dict[str, Any]]]:
    old = {finding_key(f, ignore_ports): f for f in before}
    new = {finding_key(f, ignore_ports): f for f in after}
    return {
        "fixed": [f for k, f in old.items() if k not in new],
        "still present": [f for k, f in new.items() if k in old],
        "new": [f for k, f in new.items() if k not in old],
    }


def _line(f: dict[str, Any]) -> str:
    refs = [e["ref"] for e in f.get("evidence", []) if e.get("ref")]
    where = f" ({refs[0]})" if refs else ""
    return f"  [{f['severity'].upper()}] {f['check_id']}: {f['title']}{where}"


def format_diff(diff: dict[str, list[dict[str, Any]]]) -> str:
    parts = []
    for group, items in diff.items():
        parts.append(f"{group.capitalize()} ({len(items)}):")
        parts.extend(_line(f) for f in items)
    return "\n".join(parts)


def _no_replay_warning(run_dir: str, flow_file: str) -> str:
    return (
        f"warning: {run_dir} was made before LocalHostage saved the flow and timeout it ran with "
        f"({REPLAY_FILE}). This retest reads the flow file {flow_file} as it is now and uses the "
        f"default timeout of {DEFAULT_TIMEOUT_S:g}s, so it may not repeat the original run."
    )


def run_retest(run_dir: str | None, out_dir: str | None) -> int:
    try:
        if run_dir is None:
            run_dir = str(list_run_dirs(out_dir or "runs")[-1])
        before = load_report(run_dir)
        # new runs go next to the old one unless --out says otherwise
        out = out_dir or str(Path(run_dir).resolve().parent)
        demo = before.get("demo")
        if isinstance(demo, dict) and demo.get("broken"):
            # a demo run: its servers are gone, so start the same demo again
            if not valid_name(str(demo["broken"])):
                raise RunsError(f"{run_dir} was made by the demo, but {unknown_name_message(str(demo['broken']))}")
            print(f"Demo run: starting the {demo['broken']} demo again.")
            findings, report, report_path = rerun_demo(str(demo["broken"]), out)
        else:
            cfg = config_from_dict(before["config"])
            saved = load_replay(run_dir)
            if saved is None:
                print(_no_replay_warning(run_dir, cfg.flow), file=sys.stderr)
                findings, report, report_path = run_pipeline(cfg, out)
            else:
                flow, timeout_s = saved
                findings, report, report_path = run_pipeline(cfg, out, timeout_s=timeout_s, flow=flow)
        diff = diff_findings(before["findings"], report["findings"], ignore_ports=bool(demo))
        # the diff is not stored in report.json; it is recomputed here and baked into the html
        write_html_report(report, report_path.parent, diff, Path(run_dir).name)
        write_index(report_path.parent.parent)
    except (RunsError, ConfigError, FlowError, ScanError, CheckError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"Retesting against {run_dir}\n")
    print(format_diff(diff))
    print(f"\nReport written to {report_path}")
    print(f"HTML report: {report_path.with_name(HTML_FILE)}")
    return 1 if has_serious(findings) else 0
