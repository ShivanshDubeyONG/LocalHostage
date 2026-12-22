"""`localhostage demo`: run the check on the built-in apps, so no setup is needed."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from localhostage.check_cmd import run_config, run_pipeline
from localhostage.config import Config
from localhostage.demo_apps.harness import running_app
from localhostage.pair import OnPhase, no_phase

APPS_DIR = Path(__file__).parent / "demo_apps"
FLOW = APPS_DIR / "demo.flow.yaml"
NONE = "none"
DEFAULT_BROKEN = "wrong_host"

# broken app name -> check_id it is built to trigger
BROKEN = {
    "wrong_host": "wrong_api_host",
    "localhost_baked": "localhost_in_bundle",
    "same_answer": "same_output_for_different_inputs",
    "cors_missing": "cors_blocked",
    "http_500": "http_error_status",
    "undefined_url": "undefined_in_url",
}


def demo_config(live_app: str, local_url: str, live_url: str, live_api: str) -> Config:
    return Config(
        local_url=local_url,
        live_url=live_url,
        flow=str(FLOW),
        # the live app's own API is the host the team expects to be called
        expected_api_host=urlsplit(live_api).netloc,
        # localhost_baked is about a deployed site, but here it runs on loopback
        live_is_remote=live_app == "localhost_baked",
    )


def valid_name(broken: str) -> bool:
    return broken == NONE or broken in BROKEN


def unknown_name_message(broken: str) -> str:
    names = ", ".join([*BROKEN, NONE])
    return f"unknown demo app {broken!r}. Valid names: {names}."


def rerun_demo(broken: str, out_dir: str, on_phase: OnPhase = no_phase) -> tuple[list[Any], dict[str, Any], Path]:
    """Start the demo servers again and run the pipeline once; used by retest."""
    live_app = "good" if broken == NONE else broken
    with running_app("good") as local, running_app(live_app) as live:
        cfg = demo_config(live_app, local.frontend, live.frontend, live.api)
        return run_pipeline(cfg, out_dir, demo=broken, on_phase=on_phase)


def run_demo(broken: str, out_dir: str) -> int:
    live_app = "good" if broken == NONE else broken
    if not valid_name(broken):
        print(f"error: {unknown_name_message(broken)}", file=sys.stderr)
        return 2
    print(f"Demo: local = good app, live = {live_app} app")
    # both servers stop when the block ends, also if the check raises
    with running_app("good") as local, running_app(live_app) as live:
        cfg = demo_config(live_app, local.frontend, live.frontend, live.api)
        return run_config(cfg, out_dir, demo=broken)
