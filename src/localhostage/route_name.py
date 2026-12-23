"""A route as a name and as one short line, for lists. The full address stays on the run's own page."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlsplit

INDEX = re.compile(r"^(index|default)\.\w+$", re.I)
ONE_LINE = 36  # characters; a title in a list stays on one line
EXTENSION = re.compile(r"\.(html?|php|aspx?|jsp)$", re.I)


def cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _split(route: str) -> tuple[str, str, str]:
    """(host, path, query). A single page app keeps its page after the hash: /#/cart."""
    try:
        parts = urlsplit(route)
    except ValueError:
        return "", route, ""
    if re.match(r"!?/", parts.fragment):
        path, _, query = parts.fragment.lstrip("!").partition("?")
        return parts.netloc, path, query or parts.query
    return parts.netloc, parts.path or "/", parts.query


def route_title(route: str) -> str:
    """'Hotels' for /hotels/?location=Goa, 'Rooms / Deluxe suite' for /rooms/deluxe-suite, 'Front page' for /."""
    parts = [unquote(p) for p in _split(route)[1].split("/") if p and not INDEX.match(p)]
    words = [re.sub(r"[-_+\s]+", " ", EXTENSION.sub("", p)).strip() for p in parts]
    names = [w[:1].upper() + w[1:] for w in words if w]
    if not names:
        return "Front page"
    both = " / ".join(names[-2:])
    return both if len(both) <= ONE_LINE else cut(names[-1], ONE_LINE)


def route_note(route: str) -> str:
    """'/hotels/ · location=Goa +3': the path, the first query value and how many more there are. '' for the front page."""
    site, path, query = _split(route)
    values = parse_qsl(query, keep_blank_values=True)
    first = "=".join(values[0]) if values else ""
    asked = f"{cut(first, 32)} +{len(values) - 1}" if len(values) > 1 else cut(first, 32)
    where = "" if path == "/" and not site else cut(f"{site}{path}", 60)
    return " · ".join(p for p in (where, asked) if p)
