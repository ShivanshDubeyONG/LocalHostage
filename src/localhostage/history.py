from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from localhostage.models import Severity
from localhostage.runs import RunsError, list_run_dirs, load_report


def _row(run_dir: Path) -> str:
    try:
        report = load_report(run_dir)
    except RunsError:
        return f"{run_dir.name:<20} {'unreadable':<20} (no valid report.json)"
    counts = Counter(f.get("severity") for f in report["findings"])
    detail = ", ".join(f"{counts[s.value]} {s.value}" for s in Severity if counts[s.value]) or "none"
    created = str(report.get("created", "?")).replace("T", " ")
    verdict = str(report.get("verdict", "?"))
    return f"{run_dir.name:<20} {created:<20} {verdict:<10} {len(report['findings'])} ({detail})"


def run_history(out_dir: str) -> int:
    try:
        dirs = list_run_dirs(out_dir)
    except RunsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{'run':<20} {'date':<20} {'verdict':<10} findings")
    for d in dirs:
        print(_row(d))
    return 0
