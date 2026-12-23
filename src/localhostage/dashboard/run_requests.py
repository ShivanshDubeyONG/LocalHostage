"""Which group of the Requests tab a pair of requests belongs to, and what its state is called there."""
from __future__ import annotations

from typing import Any

from localhostage.capture import RequestRecord

# order inside the flagged group: what a finding points at comes first
FLAGGED_ORDER = {"cited": 0, "differs": 1, "one-side": 2, "same": 3}


def failed_request(r: RequestRecord | None) -> bool:
    return r is not None and (bool(r.failure) or (r.status is not None and r.status >= 400))


def is_flagged(row: dict[str, Any]) -> bool:
    """A finding cites it, or it failed somewhere. A request the other side never made is not a failure by itself."""
    return row["state"] in ("cited", "differs") or failed_request(row["local"]) or failed_request(row["live"])


def state_label(row: dict[str, Any]) -> str:
    if row["state"] == "cited":
        return "Cited by a finding"
    if row["state"] == "one-side":
        side = "live" if row["local"] is None else "local"
        return f"Failed, {side} only" if is_flagged(row) else f"{side.capitalize()} only"
    if row["state"] == "differs":
        return f"Failed on {'local' if failed_request(row['local']) else 'live'}"
    return "Failed on both" if is_flagged(row) else "Matched"


def requests_lead(groups: dict[str, list[dict[str, Any]]]) -> tuple[str, list[str]]:
    """(what the Requests tab says first, how the rest divides)."""
    flagged, one_side, matched = (len(groups[k]) for k in ("flagged", "one_side", "matched"))
    total = flagged + one_side + matched
    if not total:
        return "No requests recorded", []
    title = f"{flagged} request{'' if flagged == 1 else 's'} to look at" if flagged else "No failed requests"
    facts = [f"{total} in all", f"{one_side} on one side only" if one_side else "", f"{matched} matched" if matched else ""]
    return title, [f for f in facts if f]


def group_rows(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Every row in exactly one group: flagged or failed, made on one side only, or matched."""
    calm = [r for r in rows if not is_flagged(r)]
    return {
        "flagged": sorted((r for r in rows if is_flagged(r)), key=lambda r: FLAGGED_ORDER.get(r["state"], 9)),
        "one_side": [r for r in calm if r["state"] == "one-side"],
        "matched": [r for r in calm if r["state"] != "one-side"],
    }
