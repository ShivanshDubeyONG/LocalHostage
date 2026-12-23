"""What a running job has really reached. Phases come from the pipeline itself; there is no percentage to report."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

PHASES = (("scan", "Page source"), ("local", "Local"), ("live", "Live"), ("report", "Report"))
DOING = {"scan": "Reading the live page source", "local": "Running on local", "live": "Running on live", "report": "Comparing and writing the report"}


@dataclass
class Progress:
    """Handed to run_pipeline as on_phase. Written by the run thread, read by the page."""
    phase: str = ""
    detail: str = ""
    before: str = ""  # the phase that ended when this one began
    since: float = field(default_factory=time.monotonic)

    def __call__(self, phase: str, detail: str = "") -> None:
        if phase != self.phase:
            self.before, self.since = self.phase, time.monotonic()
        self.phase, self.detail = phase, detail

    @property
    def age(self) -> float:
        return time.monotonic() - self.since


def phase_rows(progress: Progress, failed: bool = False) -> list[dict[str, str]]:
    """Each phase as done, now, stopped or waiting. A flow with variants goes back to local for the next one."""
    keys = [key for key, _ in PHASES]
    at = keys.index(progress.phase) if progress.phase in keys else -1
    rows = []
    for i, (key, label) in enumerate(PHASES):
        state = "done" if i < at else "waiting"
        if i == at:
            state = "stopped" if failed else "now"
        rows.append({"key": key, "label": label, "state": state, "detail": progress.detail if i == at else ""})
    return rows
