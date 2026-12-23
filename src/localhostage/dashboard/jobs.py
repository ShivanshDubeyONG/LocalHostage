"""Background runs for the dashboard: one at a time, through the same pipeline as the CLI.

Only the operations below exist. Each takes already-validated values; none takes a file path
from the browser (a saved flow is picked by its place in the list the server found itself).
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from playwright.sync_api import Error as PlaywrightError

from localhostage.check_cmd import run_pipeline
from localhostage.config import load_config
from localhostage.dashboard.progress import Progress
from localhostage.demo import rerun_demo
from localhostage.index_html import write_index
from localhostage.packaged import browser_help
from localhostage.quick_check import quick_config, quick_flow
from localhostage.report_html import write_html_report
from localhostage.retest import retest_once

RUNNING, DONE, FAILED = "running", "done", "failed"
MAX_JOBS_KEPT = 50


class JobBusy(Exception):
    pass


@dataclass
class Job:
    id: str
    label: str
    state: str = RUNNING
    run_name: str = ""
    error: str = ""
    started: float = field(default_factory=time.time)
    details: dict[str, str] = field(default_factory=dict)  # what was submitted, shown while it runs
    progress: Progress | None = None  # only for work that reports its phases
    ran: str = ""  # Quick Check, Saved flow, Retest or Built-in demo
    ended: float | None = None

    @property
    def elapsed(self) -> float:
        return max(0.0, (self.ended or time.time()) - self.started)


def _finish(report: dict, report_path: Path) -> Path:
    write_html_report(report, report_path.parent)
    write_index(report_path.parent.parent)
    return report_path


def quick_check_work(out_dir: str, local: str, live: str, path: str, timeout_s: float,
                     progress: Progress) -> Callable[[], Path]:
    cfg = quick_config(local, live, path)  # raises ConfigError before any job starts

    def work() -> Path:
        _, report, report_path = run_pipeline(cfg, out_dir, timeout_s=timeout_s, flow=quick_flow(path), quick_path=path,
                                              on_phase=progress)
        return _finish(report, report_path)
    return work


def saved_flow_work(out_dir: str, config_path: Path, timeout_s: float, progress: Progress) -> Callable[[], Path]:
    cfg = load_config(config_path)

    def work() -> Path:
        _, report, report_path = run_pipeline(cfg, out_dir, str(config_path), timeout_s, on_phase=progress)
        return _finish(report, report_path)
    return work


def demo_work(out_dir: str, name: str, progress: Progress) -> Callable[[], Path]:
    def work() -> Path:
        _, report, report_path = rerun_demo(name, out_dir, progress)
        return _finish(report, report_path)
    return work


def retest_work(out_dir: str, run_dir: Path, progress: Progress) -> Callable[[], Path]:
    def work() -> Path:
        return retest_once(str(run_dir), out_dir, note=lambda _: None, on_phase=progress)[2]
    return work


class JobRunner:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def running(self) -> Job | None:
        return next((j for j in self.jobs.values() if j.state == RUNNING), None)

    def start(self, label: str, work: Callable[[], Path], details: dict[str, str] | None = None,
              progress: Progress | None = None, ran: str = "") -> Job:
        with self._lock:
            busy = self.running()
            if busy is not None:
                raise JobBusy(f"Another run is still going ({busy.label}). Wait for it to finish.")
            job = Job(uuid.uuid4().hex[:12], label, details=details or {}, progress=progress, ran=ran)
            self.jobs[job.id] = job
            for old in list(self.jobs)[:-MAX_JOBS_KEPT]:
                del self.jobs[old]
        threading.Thread(target=self._run, args=(job, work), daemon=True).start()
        return job

    def _run(self, job: Job, work: Callable[[], Path]) -> None:
        try:
            job.run_name = work().parent.name
            job.ended, job.state = time.time(), DONE
        except PlaywrightError as e:
            first = (str(e).strip().splitlines() or ["browser error"])[0]
            job.error = f"The browser failed ({first}). {browser_help()}"
            job.ended, job.state = time.time(), FAILED
        except Exception as e:  # shown on the job page instead of killing the server thread
            job.error = str(e) or type(e).__name__
            job.ended, job.state = time.time(), FAILED
