from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from localhostage.config import Config
from localhostage.flow import Flow
from localhostage.runner import STEP_TIMEOUT_MS, Run, run_flow

DEFAULT_OUT_DIR = "runs"


@dataclass
class RunPair:
    variant: str
    local: Run
    live: Run


def run_dir(out_dir: str | Path, variant: str, side: str) -> Path:
    # one folder per variant and side, so run.json and screenshots never collide
    return Path(out_dir) / variant / side


def run_pair(
    config: Config, flow: Flow, out_dir: str | Path = DEFAULT_OUT_DIR, timeout_ms: int = STEP_TIMEOUT_MS,
    retry_live_once: bool = False,
) -> list[RunPair]:
    """One RunPair per variant. A failing step is stored in the run, not raised.

    retry_live_once lets the live side retry its first page load once; the local side never retries.
    """
    pairs = []
    for variant in flow.variants:
        local = run_flow(config.local_url, flow, variant, run_dir(out_dir, variant.name, "local"), timeout_ms)
        extra = {"retry_first_goto": True} if retry_live_once else {}
        live = run_flow(config.live_url, flow, variant, run_dir(out_dir, variant.name, "live"), timeout_ms, **extra)
        pairs.append(RunPair(variant.name, local, live))
    return pairs
