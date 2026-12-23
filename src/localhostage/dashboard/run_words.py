"""Short words for steps, routes and runs on the run pages."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from localhostage.capture import RequestRecord
from localhostage.dashboard.evidence_links import failed_step, step_anchor
from localhostage.route_name import cut
from localhostage.run_label import open_error
from localhostage.runner import Run, StepResult


class Code(str):
    """A piece of a sentence that is shown in the monospace face: a route, a status or an exact error."""

    code = True


class Link(str):
    """A piece of a sentence that leads somewhere on this run's pages."""

    href: str

    def __new__(cls, text: str, href: str) -> Link:
        made = super().__new__(cls, text)
        made.href = href
        return made


Phrase = tuple[str, ...]  # plain text, Code and Link, in reading order


def count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def short_route(url: str) -> str:
    """'/hotels/' from '/hotels/?location=Goa', and 'other.example/x' for a page on a site of its own."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return cut(url, 80)
    return cut(f"{parts.netloc}{parts.path or '/'}", 80)


def short_urls(text: str) -> str:
    """A sentence with every full URL in it cut to host and path. The whole address is on Steps & Console."""
    return re.sub(r"https?://[^\s,;)]+", lambda m: short_route(m[0]), text)


def query_values(url: str) -> list[tuple[str, str]]:
    try:
        return parse_qsl(urlsplit(url).query, keep_blank_values=True)
    except ValueError:
        return []


def url_text(url: str, site: str) -> str:
    """'/api/search', with the host in front when it is not the site's own."""
    path, own = short_route(url), urlsplit(site).netloc
    return path.removeprefix(own) if own and path.startswith(own + "/") else path


def request_text(request: RequestRecord, run: Run | None) -> str:
    return f"{request.method} {url_text(request.url, run.url if run else '')}"


def utc(responded_at: str) -> str:
    """'2026-12-22 22:46:41 UTC', to the second, as one looks it up in a log. The evidence has the full value."""
    return f"{responded_at[:19].replace('T', ' ')} UTC" if responded_at else ""


def first_sentence(text: Any) -> str:
    return re.split(r"(?<=\.)\s", str(text or "").strip(), maxsplit=1)[0]


def step_target(step: StepResult) -> str:
    if step.kind == "goto":
        return short_route(step.args.get("value", ""))
    return cut(step.args.get("selector") or step.args.get("value") or "", 80)


def step_text(step: StepResult) -> Code:
    return Code(f"{step.kind} {step_target(step)}".strip())


def step_error(step: StepResult) -> str:
    """'connection refused' for a page that never opened, else the error without the name of the Playwright call."""
    known = open_error(step.error) if step.kind == "goto" and step.status is None else ""
    return known or cut(re.sub(r"^Page\.\w+: ", "", step.error), 160)


def steps_text(first: int, last: int) -> str:
    return f"Step {first}" if first == last else f"Steps {first}–{last}"


def completed_text(sides: str, steps: int) -> str:
    """'All 3 steps completed on both sides'."""
    return f"{'The step' if steps == 1 else f'All {steps} steps'} completed on {sides}"


def stopped_text(side: str, run: Run | None) -> str:
    step = failed_step(run)
    return f"{side.capitalize()} stopped at step {step.index + 1}" if step else ""


def stop_fact(name: str, side: str, run: Run | None) -> Phrase:
    """'Live stopped at step 4, before #results appeared', with a link to the step."""
    step = failed_step(run)
    if step is None:
        return ()
    at = (f"{side.capitalize()} stopped at ", Link(f"step {step.index + 1}", f"steps#{step_anchor(name, side, step.index)}"))
    if step.kind in ("wait_for", "capture") and "Timeout" in step.error:
        return (*at, ", before ", Code(step_target(step)), " appeared")
    return (*at, ", ", step_text(step))


def not_run_text(side: str, run: Run | None, planned: int) -> str:
    """'Steps 3–4 did not run on live', or '' when the side got to the end."""
    if run is None or not failed_step(run) or len(run.steps) >= planned:
        return ""
    return f"{steps_text(len(run.steps) + 1, planned)} did not run on {side}"
