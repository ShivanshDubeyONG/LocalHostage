from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from localhostage.check_cmd import DEFAULT_TIMEOUT_S, CheckError, exit_code, run_pipeline
from localhostage.config import ConfigError, config_from_dict
from localhostage.demo import rerun_demo, unknown_name_message, valid_name
from localhostage.flow import FlowError
from localhostage.index_html import write_index
from localhostage.pair import OnPhase, no_phase
from localhostage.recovery import DOCUMENT_CHECKS, NOT_VERIFIED, Diff, document_identity, verify_fixed, verify_scanned
from localhostage.replay import REPLAY_FILE, load_replay, load_retry_live_once
from localhostage.report_html import HTML_FILE, write_html_report
from localhostage.run_status import COMPLETE, format_checks
from localhostage.runs import RunsError, list_run_dirs, load_report
from localhostage.scanner import ScanError

Key = tuple[Any, ...]


def _refs_key(f: dict[str, Any], ignore_ports: bool) -> Key:
    refs = {e.get("ref", "") for e in f.get("evidence", []) if e.get("ref")}
    if ignore_ports:
        refs = {re.sub(r"(?<=://)([^/:?#]+):\d+", r"\1:PORT", r) for r in refs}
    return (f["check_id"], tuple(sorted(refs)))


def finding_key(f: dict[str, Any], ignore_ports: bool = False) -> Key:
    """check_id plus the urls/files in its evidence; for a document HTTP finding, check_id plus variant and step.

    Evidence text is left out on purpose: it holds timings, request ids and output text that change between runs.
    Variant and step keep two variants apart when their goto lands on the same URL.
    ignore_ports is for demo runs, where the servers get new random ports every time.
    """
    identity = document_identity(f)
    if identity is not None:
        return (f["check_id"], identity)
    return _refs_key(f, ignore_ports)


def _same(old: dict[str, Any], new: dict[str, Any], ignore_ports: bool) -> bool:
    if finding_key(old, ignore_ports) == finding_key(new, ignore_ports):
        return True
    # a document finding saved before variant and step were recorded: match it by URLs, as before
    legacy = old.get("check_id") in DOCUMENT_CHECKS and document_identity(old) is None
    return legacy and _refs_key(old, ignore_ports) == _refs_key(new, ignore_ports)


def diff_findings(
    before: list[dict[str, Any]], after: list[dict[str, Any]], ignore_ports: bool = False
) -> dict[str, list[dict[str, Any]]]:
    old = list({finding_key(f, ignore_ports): f for f in before}.values())
    new = list({finding_key(f, ignore_ports): f for f in after}.values())
    seen = [n for n in new if any(_same(o, n, ignore_ports) for o in old)]
    return {
        "fixed": [o for o in old if not any(_same(o, n, ignore_ports) for n in new)],
        "still present": seen,
        "new": [n for n in new if n not in seen],
    }


def _line(f: dict[str, Any]) -> str:
    refs = [e["ref"] for e in f.get("evidence", []) if e.get("ref")]
    where = f" ({refs[0]})" if refs else ""
    line = f"  [{f['severity'].upper()}] {f['check_id']}: {f['title']}{where}"
    return line + (f"\n      why: {f['reason']}" if f.get("reason") else "")


def format_diff(diff: dict[str, list[dict[str, Any]]]) -> str:
    parts = []
    for group, items in diff.items():
        parts.append(f"{group.capitalize()} ({len(items)}):")
        parts.extend(_line(f) for f in items)
    return "\n".join(parts)


def unverified_when_incomplete(diff: Diff, report: dict[str, Any]) -> Diff:
    """A finding that vanished from a blocked or incomplete run may just not have been reached."""
    state = report.get("status", COMPLETE)
    if state == COMPLETE or not diff["fixed"]:
        return diff
    reason = f"this retest was {state}: {'; '.join(report.get('problems', [])) or 'not every step was compared'}"
    moved = [{**f, "reason": reason} for f in diff["fixed"]]
    return {**diff, "fixed": [], NOT_VERIFIED: diff.get(NOT_VERIFIED, []) + moved}


def _no_replay_warning(run_dir: str, flow_file: str) -> str:
    return (
        f"warning: {run_dir} was made before LocalHostage saved the flow and timeout it ran with "
        f"({REPLAY_FILE}). This retest reads the flow file {flow_file} as it is now and uses the "
        f"default timeout of {DEFAULT_TIMEOUT_S:g}s, so it may not repeat the original run."
    )


RETEST_FILE = "retest.json"


def _rerun(run_dir: str, before: dict[str, Any], out: str, note: Callable[[str], None],
           on_phase: OnPhase) -> tuple[list[Any], dict[str, Any], Path, bool]:
    demo = before.get("demo")
    if isinstance(demo, dict) and demo.get("broken"):
        # a demo run: its servers are gone, so start the same demo again
        if not valid_name(str(demo["broken"])):
            raise RunsError(f"{run_dir} was made by the demo, but {unknown_name_message(str(demo['broken']))}")
        note(f"Demo run: starting the {demo['broken']} demo again.")
        return (*rerun_demo(str(demo["broken"]), out, on_phase), False)
    cfg = config_from_dict(before["config"])
    saved = load_replay(run_dir)
    if saved is None:
        print(_no_replay_warning(run_dir, cfg.flow), file=sys.stderr)
        return (*run_pipeline(cfg, out, on_phase=on_phase), False)
    flow, timeout_s = saved
    quick = before.get("quick_check")
    quick_path = quick.get("path") if isinstance(quick, dict) else None
    return (*run_pipeline(cfg, out, timeout_s=timeout_s, flow=flow, quick_path=quick_path,
                                 retry_live_once=load_retry_live_once(run_dir), on_phase=on_phase), True)


def retest_once(
    run_dir: str, out_dir: str | None = None, note: Callable[[str], None] = print, on_phase: OnPhase = no_phase
) -> tuple[list[Any], dict[str, Any], Path, Diff]:
    """Rerun one run, write the new run folder with its html and diff, and return them. Raises on setup errors."""
    before = load_report(run_dir)
    # new runs go next to the old one unless --out says otherwise
    out = out_dir or str(Path(run_dir).resolve().parent)
    findings, report, report_path, replayed = _rerun(run_dir, before, out, note, on_phase)
    diff = diff_findings(before["findings"], report["findings"], ignore_ports=bool(before.get("demo")))
    diff = verify_scanned(verify_fixed(diff, report_path.parent, replayed), report)
    diff = unverified_when_incomplete(diff, report)
    # the diff is kept beside report.json, not in it: it compares two runs, it is not part of one
    data = {"compared_to": Path(run_dir).name, "diff": diff}
    (report_path.parent / RETEST_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
    write_html_report(report, report_path.parent, diff, Path(run_dir).name)
    write_index(report_path.parent.parent)
    return findings, report, report_path, diff


def run_retest(run_dir: str | None, out_dir: str | None) -> int:
    try:
        if run_dir is None:
            run_dir = str(list_run_dirs(out_dir or "runs")[-1])
        findings, report, report_path, diff = retest_once(run_dir, out_dir)
    except (RunsError, ConfigError, FlowError, ScanError, CheckError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"Retesting against {run_dir}\n")
    for problem in report.get("problems", []):
        print(f"error: {problem}", file=sys.stderr)
    print(format_diff(diff))
    if report.get("checks"):
        print("\n" + format_checks(report["checks"]))
    print(f"\nReport written to {report_path}")
    print(f"HTML report: {report_path.with_name(HTML_FILE)}")
    return exit_code(report, findings)
