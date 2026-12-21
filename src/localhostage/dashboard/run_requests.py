"""Which paired requests need a look, and the order the Requests tab shows them in."""
from __future__ import annotations

from typing import Any

from localhostage.capture import RequestRecord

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
