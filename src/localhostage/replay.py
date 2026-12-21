"""The flow and timeout a run actually used, saved so `retest` can run exactly that again.

The file holds the parsed flow (step order, variants and their values), not the YAML text,
so comments and keys LocalHostage ignores are not copied. Variant values are test inputs,
which is one more reason the run folder stays private.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from localhostage.flow import STEP_FIELDS, Flow, FlowError, parse_flow

REPLAY_FILE = "replay.json"
FORMAT = 1


def flow_to_data(flow: Flow) -> dict[str, Any]:
    """The flow in the same shape as the YAML file, so parse_flow can check it again on load."""
    steps = [{s.kind: s.args["value"] if STEP_FIELDS[s.kind] is None else dict(s.args)} for s in flow.steps]
    variants = [{"name": v.name, "values": dict(v.values)} for v in flow.variants]
    return {"name": flow.name, "steps": steps, "variants": variants}


def save_replay(flow: Flow, timeout_s: float, run_dir: str | Path, retry_live_once: bool = False) -> Path:
    path = Path(run_dir) / REPLAY_FILE
    data: dict[str, Any] = {"format": FORMAT, "timeout_s": timeout_s, "flow": flow_to_data(flow)}
    if retry_live_once:
        data["retry_live_once"] = True  # left out when off, so files stay as older versions wrote them
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _timeout(value: Any, path: Path) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise FlowError(f"{path} has a bad timeout_s ({value!r}). Run `localhostage check` again to make a new run.")
    return float(value)


def load_replay(run_dir: str | Path) -> tuple[Flow, float] | None:
    """The saved flow and timeout, or None for a run made before they were saved."""
    path = Path(run_dir) / REPLAY_FILE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FlowError(f"Cannot read {path}: {e}. Run `localhostage check` again to make a new run.") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT or "flow" not in data:
        raise FlowError(f"{path} is not a replay file this version can read. Run `localhostage check` again.")
    try:
        flow = parse_flow(data["flow"])
    except FlowError as e:
        raise FlowError(f"The flow saved in {path} is damaged: {e}") from e
    return flow, _timeout(data.get("timeout_s"), path)


def load_retry_live_once(run_dir: str | Path) -> bool:
    """Whether the run was made with --retry-live-once. False for older runs and for anything unreadable."""
    try:
        data = json.loads((Path(run_dir) / REPLAY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("retry_live_once") is True
