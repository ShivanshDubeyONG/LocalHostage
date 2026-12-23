"""The Retest tab: what a retest says about the findings of the run it repeated. Read from the retest.json beside the report."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from localhostage.dashboard.run_words import count, short_urls
from localhostage.recovery import NOT_VERIFIED
from localhostage.retest import RETEST_FILE
from localhostage.run_label import when

# the groups that still need work first; only the ones a retest.json has are shown
RETEST_ORDER = ["still present", "new", NOT_VERIFIED, "fixed"]


def _title(size: dict[str, int]) -> str:
    """The one thing to know: the first group that is not empty, and never without what could not be verified."""
    first = next((g for g in RETEST_ORDER if size.get(g)), None)
    if first is None:
        return "No findings in either run"
    n = size[first]
    if first == "fixed":
        return f"All {n} earlier findings are fixed" if n > 1 else "1 earlier finding is fixed"
    title = count(n, "new finding") if first == "new" else f"{count(n, 'earlier finding')} {'are' if n > 1 else 'is'} {first}"
    unsure = 0 if first == NOT_VERIFIED else size.get(NOT_VERIFIED, 0)
    return title + (f", {unsure} not verified" if unsure else "")


def _run_time(name: str) -> str:
    """'23 Dec 2026, 20:58' from the folder name 20261223-205822, or the name as it is."""
    try:
        return ", ".join(when(datetime.strptime(name[:15], "%Y%m%d-%H%M%S").isoformat()))
    except ValueError:
        return name


def retest_view(run_dir: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((run_dir / RETEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("diff"), dict):
        return None
    diff = data["diff"]
    keys = [k for k in RETEST_ORDER if k in diff] + [k for k in diff if k not in RETEST_ORDER]
    groups = [(k, [{**f, "reason": short_urls(str(f.get("reason") or ""))} for f in diff[k]] if isinstance(diff[k], list) else []) for k in keys]
    before = str(data.get("compared_to") or "")
    return {"compared_to": before, "before": _run_time(before), "groups": groups, "title": _title({k: len(items) for k, items in groups})}
