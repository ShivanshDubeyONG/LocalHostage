"""What the page of a run in progress says: which check it is, where it has got to, and what stopped it.

Only recorded state is used: what was submitted, the phase the pipeline reported, and the clock.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from localhostage.dashboard.jobs import FAILED, RUNNING, Job
from localhostage.dashboard.progress import DOING, phase_rows
from localhostage.dashboard.run_words import short_route
from localhostage.replay import load_replay
from localhostage.run_label import checked, host, kind
from localhostage.runs import load_report
from localhostage.site_name import project_name

FIELDS = [("local", "Local URL"), ("live", "Live URL"), ("path", "Route"), ("flow", "Flow"), ("demo", "Built-in demo"), ("timeout", "Timeout (s)")]


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"


def retest_details(run_dir: Path) -> dict[str, str]:
    """What a retest repeats, for its waiting page. Raises RunsError when the run cannot be read."""
    report = load_report(run_dir)
    of, saved = kind(report), load_replay(run_dir)
    if of == "demo":
        return {"demo": checked(report)}
    details = {"local": str(report["config"].get("local_url") or ""), "live": str(report["config"].get("live_url") or ""),
               "path" if of == "route" else "flow": checked(report)}
    return {**details, "timeout": f"{saved[1]:g}"} if saved else details


def job_view(job: Job) -> dict[str, Any]:
    details, progress = job.details, job.progress
    what = short_route(details["path"]) if details.get("path") else details.get("flow") or details.get("demo") or job.label
    detail = f", {progress.detail}" if progress and progress.detail else ""
    phase = progress.phase if progress else ""
    return {
        "job": job,
        "what": what,
        "about": " · ".join(p for p in (project_name(host(details.get("live"))) if details.get("live") else "", job.ran) if p),
        "fields": [(key, label, details[key]) for key, label in FIELDS if details.get(key)],
        "now": DOING.get(phase, "Starting") + detail,
        "stopped": f"The run stopped while {DOING[phase][0].lower()}{DOING[phase][1:]}{detail}" if phase else "The run stopped before its first stage" if progress else "The run stopped",
        "sleepy": phase in ("scan", "live"),
        "clock": clock(job.elapsed),
        "phases": phase_rows(progress, job.state == FAILED) if progress else [],
        "refresh": job.state == RUNNING,
        "again": details if job.ran == "Quick Check" and job.state == FAILED else {},
    }
