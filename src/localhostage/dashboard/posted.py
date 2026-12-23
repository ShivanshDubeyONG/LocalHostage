"""Read a posted form within fixed limits. Anything else is None, and the server refuses it."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs

MAX_FORM_BYTES = 8 * 1024
DRAIN_BYTES = 64 * 1024  # bodies up to this size are read and refused politely; larger ones get the connection closed


def posted_fields(handler: BaseHTTPRequestHandler) -> dict[str, str] | None:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        length = -1
    if not 0 <= length <= DRAIN_BYTES:
        handler.close_connection = True  # the unread body must not be parsed as the next request
        return None
    # read the body even when it is refused: answering first can reset the connection on Windows
    body = handler.rfile.read(length)
    if length > MAX_FORM_BYTES:
        return None
    if handler.headers.get("Content-Type", "").split(";")[0].strip() != "application/x-www-form-urlencoded":
        return None
    fields = parse_qs(body.decode("utf-8", "replace"), max_num_fields=20)
    return {k: v[0].strip() for k, v in fields.items()}
