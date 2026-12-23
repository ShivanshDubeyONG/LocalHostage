"""Which recorded things are one event: the same answer, the same request, the same error message.

run.json keeps no order between steps, requests and console messages, so nothing here is concluded from timing.
Two things are tied only when the records allow a single reading; otherwise they stay separate.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from localhostage.bundle_refs import names_address
from localhostage.capture import RequestRecord
from localhostage.dashboard.run_requests import failed_request
from localhostage.runner import Run

ANSWER = re.compile(r"Failed to load resource: the server responded with a status of (\d{3})")
FRAME = re.compile(r"\bat (?:(\S.*?) \()?(https?://[^\s()]+):(\d+):(\d+)")
FOUND_HOSTS = "hosts found in bundle: "  # how scan_checks words its evidence
BROWSER_CHECKS = {"page_error_live": "JavaScript error", "console_error_live": "Console error"}
OPENS_PAGES = ("click", "press")
LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::\d+)?")


def _logged(run: Run) -> list[str]:
    return [c.text for c in run.console if c.type == "error"]


def answer_messages(run: Run) -> dict[str, RequestRecord]:
    """Console message -> the request it is about.

    Chromium logs one 'Failed to load resource' per error answer and leaves out the URL, so this is
    only certain for a status that came back once and was logged once.
    """
    codes = [(text, int(m[1])) for text in _logged(run) if (m := ANSWER.match(text))]
    found = {}
    for text, code in codes:
        about = [r for r in run.requests if r.status == code]
        if len(about) == 1 and sum(c == code for _, c in codes) == 1:
            found[text] = about[0]
    return found


def repeated_errors(run: Run) -> dict[str, str]:
    """Console message -> the uncaught error it repeats. The page error has no type name: 'TypeError: x' is logged for 'x'."""
    found = {}
    for text in _logged(run):
        first = text.split("\n", 1)[0]
        same = next((e for e in run.page_errors if e and (first == e or first.endswith(f": {e}"))), None)
        if same is not None:
            found[text] = same
    return found


def stack_top(run: Run, error: str) -> tuple[str, str, str] | None:
    """(function, script URL, 'line:column') of the first script in the stack logged with this error, when there is one."""
    for text in (error, *(t for t, e in repeated_errors(run).items() if e == error)):
        frame = FRAME.search(text)
        if frame:
            return frame[1] or "", frame[2], f"{frame[3]}:{frame[4]}"
    return None


def _left_the_page(run: Run, request: RequestRecord) -> bool:
    """The flow can have gone to this page itself: it clicked or pressed something since its last goto, and stayed on that site.

    Chromium calls an embedded frame a document too, and run.json does not tell them apart.
    """
    last = next((s for s in reversed(run.steps) if s.kind in ("goto", *OPENS_PAGES)), None)
    page = next((s.final_url for s in reversed(run.steps) if s.final_url), run.url)
    return last is not None and last.kind in OPENS_PAGES and urlsplit(request.url).netloc == urlsplit(page).netloc


def failed_page(variant: dict[str, Any], side: str) -> dict[str, Any] | None:
    """The row of the last page a side asked for, when it came back as an error and no goto step reports it.

    That is a form or a link of the flow that led to an error page. The step after it only says that something did not appear.
    """
    run, other = variant["runs"][side], "local" if side == "live" else "live"
    last = next((r for r in reversed(run.requests) if r.resource_type == "document"), None) if run else None
    if last is None or (last.status or 0) < 400 or not _left_the_page(run, last):
        return None
    if last.method == "GET" and any(s.kind == "goto" and s.final_url == last.url and s.status == last.status for s in run.steps):
        return None
    row = next((r for r in variant["rows"] if r[side] is last), None)
    return None if row is None or failed_request(row[other]) else row


def on_error_page(run: Run | None) -> bool:
    """The only page this side ever loaded was a server error, so whatever it logged was logged there."""
    return bool(run and len(run.steps) == 1 and (run.steps[0].status or 0) >= 500)


def not_compared(finding: dict[str, Any], local: Run | None) -> str:
    """A live browser error means little when local never got to run the same page."""
    if finding.get("check_id") in BROWSER_CHECKS and local and local.steps and not local.steps[0].ok:
        return "Local stopped at step 1 and never ran this page, so this may not be a difference."
    return ""


def _live_refs(finding: dict[str, Any]) -> set[str]:
    return {str(e["ref"]).rstrip("/") for e in finding.get("evidence", []) if e.get("ref") and e.get("kind") == "request" and e.get("side", "live") == "live"}


def named_hosts(finding: dict[str, Any]) -> set[str]:
    """The hosts a finding about the API host saw, in requests or in built files."""
    of, hosts = finding.get("check_id"), set()
    if of in ("wrong_api_host", "live_requests_localhost"):
        hosts = {urlsplit(r).netloc.lower() for r in _live_refs(finding)}
    for e in finding.get("evidence", []):
        detail = str(e.get("detail", ""))
        if of == "unexpected_api_host" and FOUND_HOSTS in detail:
            hosts |= set(detail.split(FOUND_HOSTS, 1)[1].split(", "))
        elif of == "localhost_in_bundle":
            hosts |= set(LOCAL_HOST.findall(detail))
    return hosts - {""}


def quotes_a_local_url(finding: dict[str, Any]) -> bool:
    """False for a finding of an older scan, which also counted the bare word, as in s.indexOf("localhost")."""
    return any(names_address(str(e.get("detail", ""))) for e in finding.get("evidence", []))


def same_event(finding: dict[str, Any], lead: dict[str, Any], run: Run | None) -> str:
    """How a finding is the same event as the one the page leads with, or '' when it stands on its own."""
    refs = _live_refs(finding)
    if refs and refs <= _live_refs(lead):
        return "This is about the same request as the result above."
    if named_hosts(finding) & named_hosts(lead):
        return "This names the same host as the result above."
    if finding.get("check_id") in BROWSER_CHECKS and lead.get("check_id") in ("document_http_error", "document_http_error_both") and on_error_page(run):
        return "This was logged on the error page of the result above."
    if run and lead.get("check_id") == "page_error_live" and finding.get("check_id") == "console_error_live":
        repeats = {t[:500] for t in repeated_errors(run)}  # evidence keeps the first 500 characters
        if all(e.get("detail") in repeats for e in finding.get("evidence", [])):
            return "This is the same error as the result above, as the page logged it."
    return ""
