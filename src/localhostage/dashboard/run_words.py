"""Short words for steps, routes and runs on the run pages."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlsplit

from localhostage.capture import RequestRecord
from localhostage.dashboard.evidence_links import failed_step
from localhostage.run_label import open_error
from localhostage.runner import Run, StepResult


class Code(str):
    """A piece of a sentence that is shown in the monospace face: a route, a status or an exact error."""

    code = True


Phrase = tuple[str, ...]  # plain text and Code, in reading order


def cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def short_route(url: str) -> str:
    """'/hotels/' from '/hotels/?location=Goa', and 'other.example/x' for a page on a site of its own."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return cut(url, 80)
    return cut(f"{parts.netloc}{parts.path or '/'}", 80)


def query_values(url: str) -> list[tuple[str, str]]:
    try:
        return parse_qsl(urlsplit(url).query, keep_blank_values=True)
    except ValueError:
        return []


def request_text(request: RequestRecord, run: Run | None) -> str:
    """'GET /api/search', with the host in front when it is not the site's own."""
    path = short_route(request.url)
    own = short_route(run.url).split("/", 1)[0] if run else ""
    return f"{request.method} {path.removeprefix(own) if own and path.startswith(own + '/') else path}"


def step_target(step: StepResult) -> str:
    if step.kind == "goto":
        return short_route(step.args.get("value", ""))
    return cut(step.args.get("selector") or step.args.get("value") or "", 80)


def step_error(step: StepResult) -> str:
    """'connection refused' for a page that never opened, else the error without the name of the Playwright call."""
    known = open_error(step.error) if step.kind == "goto" and step.status is None else ""
    return known or cut(re.sub(r"^Page\.\w+: ", "", step.error), 160)


def steps_text(first: int, last: int) -> str:
    return f"Step {first}" if first == last else f"Steps {first}–{last}"


def stopped_text(side: str, run: Run | None) -> str:
    step = failed_step(run)
    return f"{side.capitalize()} stopped at step {step.index + 1}" if step else ""


def not_run_text(side: str, run: Run | None, planned: int) -> str:
    """'Steps 3–4 did not run on live', or '' when the side got to the end."""
    if run is None or not failed_step(run) or len(run.steps) >= planned:
        return ""
    return f"{steps_text(len(run.steps) + 1, planned)} did not run on {side}"
