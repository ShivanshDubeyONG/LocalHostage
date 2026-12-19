from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from localhostage.capture import RequestRecord

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
# date, T or space, time, optional fraction, optional Z or +hh:mm / +hhmm
TIMESTAMP_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
# applied in this order
DEFAULT_MASKS = [(UUID_RE, "<uuid>"), (TIMESTAMP_RE, "<time>")]
CUSTOM_PLACEHOLDER = "<masked>"


def mask_text(text: str, masks: list[str] | None = None) -> str:
    """Blank UUIDs and ISO timestamps, then each config regex.

    Config regexes are validated by config.py. A Config built by hand with a bad
    regex raises re.error here.
    """
    for pattern, placeholder in DEFAULT_MASKS:
        text = pattern.sub(placeholder, text)
    for pattern in masks or []:
        text = re.sub(pattern, CUSTOM_PLACEHOLDER, text)
    return text


def extract_host(url: str) -> str:
    """Lowercase host, plus ':port' when the URL names one. '' if there is no host."""
    parts = urlsplit(url)
    host = parts.hostname
    if not host:
        return ""
    if ":" in host:
        host = f"[{host}]"  # IPv6 literal
    try:
        port = parts.port
    except ValueError:
        return host  # port is not a number
    return f"{host}:{port}" if port is not None else host


def request_key(req: RequestRecord) -> tuple[str, str]:
    """Method and path. Host, query string and a trailing slash are ignored."""
    path = urlsplit(req.url).path
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return req.method.upper(), path or "/"


@dataclass
class RequestPairing:
    pairs: list[tuple[RequestRecord, RequestRecord]] = field(default_factory=list)
    only_local: list[RequestRecord] = field(default_factory=list)
    only_live: list[RequestRecord] = field(default_factory=list)


def pair_requests(local: list[RequestRecord], live: list[RequestRecord]) -> RequestPairing:
    """Pair by method+path. The same key repeated is paired in order (1st with 1st)."""
    waiting: dict[tuple[str, str], list[RequestRecord]] = defaultdict(list)
    for req in live:
        waiting[request_key(req)].append(req)
    taken: set[int] = set()
    result = RequestPairing()
    for req in local:
        queue = waiting.get(request_key(req))
        if queue:
            match = queue.pop(0)
            taken.add(id(match))
            result.pairs.append((req, match))
        else:
            result.only_local.append(req)
    result.only_live = [r for r in live if id(r) not in taken]
    return result
