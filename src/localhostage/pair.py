from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from localhostage.config import Config
from localhostage.flow import Flow
from localhostage.runner import Run, run_flow

DEFAULT_OUT_DIR = "runs"


@dataclass
class RunPair:
    variant: str
    local: Run
    live: Run


def run_dir(out_dir: str | Path, variant: str, side: str) -> Path:
    # one folder per variant and side, so run.json and screenshots never collide
    return Path(out_dir) / variant / side


def run_pair(config: Config, flow: Flow, out_dir: str | Path = DEFAULT_OUT_DIR) -> list[RunPair]:
    """One RunPair per variant. A failing step is stored in the run, not raised."""
    pairs = []
    for variant in flow.variants:
        local = run_flow(config.local_url, flow, variant, run_dir(out_dir, variant.name, "local"))
        live = run_flow(config.live_url, flow, variant, run_dir(out_dir, variant.name, "live"))
        pairs.append(RunPair(variant.name, local, live))
    return pairs
