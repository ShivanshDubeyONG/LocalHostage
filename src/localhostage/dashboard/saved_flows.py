"""The saved flows the dashboard offers to run: config files in the folder serve was started in."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from localhostage.check_cmd import flow_path
from localhostage.config import ConfigError, load_config
from localhostage.flow import FlowError, load_flow
from localhostage.route_name import route_note
from localhostage.run_label import flow_title, host
from localhostage.save_flow import EXAMPLE_CONFIG


@dataclass
class SavedFlow:
    index: int
    file: str
    name: str = ""
    route: str = ""  # the page it opens first, '' for the front page
    local_url: str = ""
    live_url: str = ""
    live_host: str = ""
    error: str = ""


def _read(index: int, path: Path) -> SavedFlow:
    try:
        cfg = load_config(path)
        flow = load_flow(flow_path(cfg.flow, str(path)))  # the same lookup the run does
    except (ConfigError, FlowError) as e:
        return SavedFlow(index, path.name, error=str(e))
    route = next((s.args["value"] for s in flow.steps if s.kind == "goto"), "")
    return SavedFlow(index, path.name, flow_title(flow.name, Path(cfg.flow).name), route_note(route), cfg.local_url, cfg.live_url, host(cfg.live_url))


def find_saved_flows(folder: Path) -> list[SavedFlow]:
    """localhostage.yaml and localhostage.<name>.yaml, without the example config that ships with the project."""
    files = [p for p in sorted(folder.glob("localhostage*.yaml")) if p.name != EXAMPLE_CONFIG]
    return [_read(i, path) for i, path in enumerate(files)]


def pick_saved_flow(folder: Path, index: str, file: str) -> SavedFlow | None:
    """The listed flow a Run button stood for. Both its place and its file name must still match, so a list that
    changed since the page was opened can never start another flow. The name is only compared, never opened."""
    if not index.isdecimal():
        return None
    return next((f for f in find_saved_flows(folder) if f.index == int(index) and f.file == file), None)
