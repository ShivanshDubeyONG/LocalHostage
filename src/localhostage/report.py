from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from localhostage.config import Config
from localhostage.models import Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run

REPORT_FILE = "report.json"
SERIOUS = {Severity.HIGH, Severity.MEDIUM}


def new_run_dir(out_dir: str | Path, now: datetime | None = None) -> Path:
    """runs/<timestamp>; a counter is added if the same second was already used."""
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    path = Path(out_dir) / stamp
    n = 2
    while path.exists():
        path = Path(out_dir) / f"{stamp}-{n}"
        n += 1
    path.mkdir(parents=True)
    return path


def has_serious(findings: list[Finding]) -> bool:
    return any(f.severity in SERIOUS for f in findings)


def _run_summary(run: Run) -> dict[str, Any]:
    failed = [s for s in run.steps if not s.ok]
    return {
        "url": run.url,
        "ok": run.ok,
        "steps": len(run.steps),
        # stored indices are 0-based; people count steps from 1
        "failed_step": f"step {failed[0].index + 1} ({failed[0].kind}): {failed[0].error}" if failed else "",
        "requests": len(run.requests),
        "console_messages": len(run.console),
        "page_errors": len(run.page_errors),
        "captures": run.captures,
    }


def build_report(
    config: Config, findings: list[Finding], pairs: list[RunPair], created: datetime, demo: str | None = None
) -> dict[str, Any]:
    report = {
        "created": created.isoformat(timespec="seconds"),
        "verdict": "fail" if has_serious(findings) else "pass",
        "config": asdict(config),
        "findings": [f.to_dict() for f in findings],
        "runs": [
            {"variant": p.variant, "local": _run_summary(p.local), "live": _run_summary(p.live)}
            for p in pairs
        ],
    }
    if demo:
        # retest needs this: the demo servers are gone, so it starts them again
        report["demo"] = {"broken": demo}
    return report


def write_report(report: dict[str, Any], run_dir: str | Path) -> Path:
    path = Path(run_dir) / REPORT_FILE
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path
