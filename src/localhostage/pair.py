from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from localhostage.config import Config
from localhostage.flow import Flow
from localhostage.runner import STEP_TIMEOUT_MS, Run, run_flow

DEFAULT_OUT_DIR = "runs"
OnPhase = Callable[[str, str], None]  # (phase, detail), called when that part of a run starts


def no_phase(phase: str, detail: str) -> None:
    pass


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
    retry_live_once: bool = False, on_phase: OnPhase = no_phase,
) -> list[RunPair]:
    """One RunPair per variant. A failing step is stored in the run, not raised.

    retry_live_once lets the live side retry its first page load once; the local side never retries.
    """
    pairs = []
    total = len(flow.variants)
    for n, variant in enumerate(flow.variants, 1):
        detail = f"variant {variant.name}, {n} of {total}" if total > 1 else ""
        on_phase("local", detail)
        local = run_flow(config.local_url, flow, variant, run_dir(out_dir, variant.name, "local"), timeout_ms)
        on_phase("live", detail)
        extra = {"retry_first_goto": True} if retry_live_once else {}
        live = run_flow(config.live_url, flow, variant, run_dir(out_dir, variant.name, "live"), timeout_ms, **extra)
        pairs.append(RunPair(variant.name, local, live))
    return pairs
