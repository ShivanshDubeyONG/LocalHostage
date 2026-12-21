"""The "Download shareable summary" file: the same allowlisted JSON as `localhostage export`, never a raw run file."""
from __future__ import annotations

import json
from pathlib import Path

from localhostage.export_cmd import build_export
from localhostage.runs import load_report

SUMMARY_PATH = "summary.json"


def summary_download(run_dir: Path) -> tuple[bytes, str]:
    """(body, file name). Raises RunsError or ExportError when the run cannot be summarised."""
    body = json.dumps(build_export(load_report(run_dir)), indent=2) + "\n"
    # run_dir.name already matched the server's run-name pattern, so it is safe in a header
    return body.encode("utf-8"), f"localhostage-summary-{run_dir.name}.json"
