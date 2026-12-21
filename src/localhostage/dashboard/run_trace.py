"""The local/live trace and the compact comparison on a run's Overview. Built from run.json data only."""
from __future__ import annotations

from itertools import zip_longest
from typing import Any, Callable
from urllib.parse import urlsplit

from localhostage.capture import RequestRecord
from localhostage.runner import Run, StepResult

SIDES = ("local", "live")
# rows that need a look come first on the Requests tab, in this order
ATTENTION_ORDER = {"cited": 0, "differs": 1, "one-side": 2, "same": 3}


def failed_request(r: RequestRecord | None) -> bool:
    return r is not None and (bool(r.failure) or (r.status is not None and r.status >= 400))


def needs_look(row: dict[str, Any]) -> bool:
    """Flagged by the pairing, or failed on at least one side (a 500 on both sides is not 'same' to a reader)."""
    return row["state"] != "same" or failed_request(row["local"]) or failed_request(row["live"])


def split_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    look = sorted((r for r in rows if needs_look(r)), key=lambda r: ATTENTION_ORDER.get(r["state"], 9))
    return look, [r for r in rows if not needs_look(r)]


def _step_box(step: StepResult | None, number: int, href: str) -> dict[str, Any]:
    if step is None:
        return {"n": number, "state": "not-run", "href": "", "label": f"step {number}: not run"}
    state = "ok" if step.ok else "failed"
    return {"n": number, "state": state, "href": href, "label": f"step {number} {step.kind}: {state}"}


def step_lanes(name: str, runs: dict[str, Run | None], anchor: Callable[[str, str, int], str]) -> dict[str, list]:
    pairs = list(zip_longest(*(runs[s].steps if runs[s] else [] for s in SIDES)))
    lanes: dict[str, list] = {s: [] for s in SIDES}
    for i, pair in enumerate(pairs):
        for side, step in zip(SIDES, pair):
            lanes[side].append(_step_box(step, i + 1, f"steps#{anchor(name, side, i if step is None else step.index)}"))
    return lanes


def _label(r: RequestRecord) -> str:
    status = r.status if r.status is not None else "no answer"
    return f"{r.method} {status} {urlsplit(r.url).path or '/'}"


def request_lanes(rows: list[dict[str, Any]]) -> dict[str, list]:
    """One tick per request on each side, placed by its order in the run. Ticks that need a look link to their row."""
    n = len(rows)
    lanes: dict[str, list] = {s: [] for s in SIDES}
    for i, row in enumerate(rows):
        look = needs_look(row)
        for side in SIDES:
            r = row[side]
            if r is None:
                continue
            lanes[side].append({
                "pos": round((i + 0.5) / n * 100, 2),
                "state": "failed" if failed_request(r) else row["state"],
                "href": f"requests#{row['anchor']}" if look else "",
                "label": _label(r),
            })
    return lanes


def _status_text(code: int | None) -> str:
    return "no answer" if code is None else f"HTTP {code}"


def _path(url: str) -> str:
    return urlsplit(url).path or "/"


def compare_rows(env: dict[str, dict[str, Any]], runs: dict[str, Run | None], compared: bool = True) -> list[dict[str, Any]]:
    """Rows of the local/live table. 'differs' marks a row where live is not what local was.

    A blocked run was never compared (one side did not open), so no row is marked there."""
    if any(env[s].get("missing") for s in SIDES):
        return []
    a, b = env["local"], env["live"]
    steps = {s: f"{sum(st.ok for st in runs[s].steps)} of {len(runs[s].steps)} ok" for s in SIDES}
    rows = [
        ("url", "Opened", a["url"], b["url"], False),
        ("status", "First page", _status_text(a["status"]), _status_text(b["status"]), a["status"] != b["status"]),
        ("final", "Ended on", _path(a["final_url"]) if a["final_url"] else "-", _path(b["final_url"]) if b["final_url"] else "-",
         bool(a["final_url"] and b["final_url"]) and _path(a["final_url"]) != _path(b["final_url"])),
        ("steps", "Steps", steps["local"], steps["live"], steps["local"] != steps["live"]),
        ("stopped", "Stopped at", a["failed"] or "finished every step", b["failed"] or "finished every step", a["failed"] != b["failed"]),
        ("requests", "Requests", str(a["requests"]), str(b["requests"]), False),
        ("errors", "Browser errors", str(a["errors"]), str(b["errors"]), a["errors"] != b["errors"]),
    ]
    return [{"key": k, "label": label, "local": lv, "live": rv, "differs": d and compared} for k, label, lv, rv, d in rows]
