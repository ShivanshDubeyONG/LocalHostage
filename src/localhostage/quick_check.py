"""Quick Check: open one route on local and live and compare, with no config or flow file.

It builds a one-step flow in memory and runs the normal pipeline, so the report,
retest and history work the same as for a YAML flow. No file is written outside the run folder.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from localhostage.config import Config, ConfigError, is_loopback_url
from localhostage.flow import DEFAULT_VARIANT, Flow, Step, Variant

DEFAULT_PATH = "/"
QUICK_FLOW_PREFIX = "quick check: "


def check_path(path: str) -> str:
    if not path.startswith("/") or path.startswith("//") or any(c.isspace() for c in path):
        hint = ""
        if re.match(r"[A-Za-z]:[\\/]", path):
            # Git Bash (MSYS) rewrites an argument like /search into C:/Program Files/Git/search
            hint = " Git Bash turned it into a Windows path; run the command with MSYS_NO_PATHCONV=1 in front."
        raise ConfigError(
            f"--path must be a route on the site starting with a single /, like /search, got {path!r}.{hint}"
        )
    return path


def check_target(flag: str, url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ConfigError(f"{flag} must be a full URL starting with http:// or https://, got {url!r}.")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ConfigError(
            f"{flag} should be the site's base URL ({parsed.scheme}://{parsed.netloc}); put the route in --path."
        )
    return url.rstrip("/")


def quick_flow(path: str) -> Flow:
    return Flow(name=f"quick check {path}", steps=[Step("goto", {"value": path})], variants=[Variant(DEFAULT_VARIANT)])


def quick_config(local_url: str, live_url: str, path: str) -> Config:
    local = check_target("--local", local_url)
    live = check_target("--live", live_url)
    if local == live:
        raise ConfigError("--local and --live are the same URL, so there is nothing to compare.")
    return Config(
        local_url=local,
        live_url=live,
        flow=QUICK_FLOW_PREFIX + path,
        live_is_remote=not is_loopback_url(live),
    )


def ignored_config_note(default_config: str) -> str | None:
    if Path(default_config).exists():
        return f"note: {default_config} is here but not used; Quick Check only uses --local, --live and --path."
    return None


def run_quick_check(local_url: str, live_url: str, path: str, out_dir: str, timeout_s: float, default_config: str,
                    ci: bool = False, retry_live_once: bool = False) -> int:
    from localhostage.check_cmd import ci_invalid, run_config  # check_cmd is the heavier import (playwright)

    try:
        path = check_path(path)
        cfg = quick_config(local_url, live_url, path)
    except ConfigError as e:
        if ci:
            return ci_invalid("invalid_input", "--local, --live or --path is not valid. Run without --ci to see why.")
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not ci:
        note = ignored_config_note(default_config)
        if note:
            print(note, file=sys.stderr)
        print(f"Quick Check: {cfg.local_url}{path} (local) vs {cfg.live_url}{path} (live)\n")
    return run_config(cfg, out_dir, timeout_s=timeout_s, flow=quick_flow(path), quick_path=path, ci=ci,
                      retry_live_once=retry_live_once)
