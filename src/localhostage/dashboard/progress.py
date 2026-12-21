"""What a running job has really reached. Phases come from the pipeline itself; there is no percentage to report."""
from __future__ import annotations

from dataclasses import dataclass

PHASES = (
    ("scan", "Read the live page source"),
    ("local", "Run on local"),
    ("live", "Run on live"),
    ("report", "Compare and write the report"),
)


@dataclass
class Progress:
    """Handed to run_pipeline as on_phase. Written by the run thread, read by the page."""
    phase: str = ""
    detail: str = ""

    def __call__(self, phase: str, detail: str = "") -> None:
        self.phase, self.detail = phase, detail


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
