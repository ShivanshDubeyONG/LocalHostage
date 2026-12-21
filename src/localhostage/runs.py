from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from localhostage.report import REPORT_FILE


RUN_NAME = re.compile(r"\d{8}-\d{6}(?:-\d+)?")  # the folder name every run gets


class RunsError(Exception):
    pass


def _order(path: Path) -> tuple[str, int]:
    # 20240101-120000 sorts before 20240101-120000-2
    m = re.fullmatch(r"(\d{8}-\d{6})(?:-(\d+))?", path.name)
    return (m.group(1), int(m.group(2) or 1)) if m else (path.name, 0)


def list_run_dirs(out_dir: str | Path) -> list[Path]:
    """Run folders in the runs folder, oldest first."""
    root = Path(out_dir)
    if not root.is_dir():
        raise RunsError(f"No runs folder at {root}. Run `localhostage check` first.")
    dirs = sorted((d for d in root.iterdir() if d.is_dir()), key=_order)
    if not dirs:
        raise RunsError(f"No runs found in {root}. Run `localhostage check` first.")
    return dirs


def load_report(run_dir: str | Path) -> dict[str, Any]:
    path = Path(run_dir) / REPORT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RunsError(f"No {REPORT_FILE} in {run_dir}. Pass a folder made by `localhostage check`.") from None
    except (OSError, ValueError) as e:
        raise RunsError(f"Cannot read {path}: {e}. Delete that run folder or pick another one.") from e
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list) or not isinstance(data.get("config"), dict):
        raise RunsError(f"{path} does not look like a LocalHostage report (needs 'config' and 'findings').")
    return data
