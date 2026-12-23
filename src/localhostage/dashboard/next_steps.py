"""What to do about a finding: where to look first, what the run cannot tell, and how to see that a fix worked.

Every sentence is filled from recorded values. A cause is never named. Where the run has nothing specific to add,
the guidance the check itself wrote is used, and a check that could only list guesses gets no advice.
"""
from __future__ import annotations

import re
from typing import Any, Callable
from urllib.parse import urlsplit

from localhostage.dashboard.advice import FIXED, RETEST, ROUTE_ONLY, Advice, and_step
from localhostage.dashboard.evidence_links import failed_step, request_row
from localhostage.dashboard.host_steps import built_host, built_localhost, localhost_request, wrong_host
from localhostage.dashboard.run_data import OTHER, RunData
from localhostage.dashboard.run_events import failed_page, stack_top
from localhostage.dashboard.run_words import Code, Link, Phrase, first_sentence, request_text, step_target, step_text, steps_text, url_text, utc
from localhostage.run_label import open_error
from localhostage.runner import Run, StepResult

LOGS = {"live": "the live server's logs", "local": "the local server's output"}
READS_PAGE = ("wait_for", "expect_text", "capture")  # steps that only pass when something is on the page
VAGUE = {"console_error_live", "slow_response", "fallback_signal"}  # their guidance is a list of possible causes
IN_FULL = {"check_crashed", "output_differs_from_local"}  # the second sentence of these is needed too
NO_ANSWER = {
    "connection refused": ("Check that the server at ", " is running and listens there."),
    "host not found": ("Check the host name ", ". The browser could not resolve it."),
    "certificate not trusted": ("Check the HTTPS certificate of ", "."),
    "no HTTPS on this port": ("Check the scheme and port of ", ". It did not answer as an HTTPS server."),
}


def log_entry(side: str, url: str, site: str, step: StepResult | None = None) -> Phrase:
    """'Open the live server's logs at ... and find GET /hotels/, request ID ...'. A value that was not recorded is left out."""
    at: Phrase = (" at ", Code(utc(step.responded_at))) if step and step.responded_at else ()
    request_id: Phrase = (", request ID ", Code(step.request_id)) if step and step.request_id else ()
    return (f"Open {LOGS[side]}", *at, " and find ", Code(f"GET {url_text(url, site)}"), *request_id, ".")


def _route_note(data: RunData) -> Phrase:
    return ROUTE_ONLY if data.quick else ()


def _then_runs(run: Run | None, data: RunData) -> str:
    """' and steps 4-6 should run', when a side stopped before the end of the flow."""
    if run is None or not failed_step(run) or len(run.steps) >= data.planned:
        return ""
    return f", and {steps_text(len(run.steps) + 1, data.planned).lower()} should run"


def _page_step(f: dict[str, Any], side: str, run: Run | None) -> StepResult | None:
    at = next((e["step_index"] for e in f.get("evidence", []) if isinstance(e.get("step_index"), int)), None)
    return next((s for s in run.steps if s.index == at), failed_step(run)) if run else None


def _page(f: dict[str, Any], data: RunData) -> Advice:
    """A page load that one side, or both, answered with an HTTP error."""
    code = {e.get("side"): e.get("status") for e in f.get("evidence", []) if isinstance(e.get("status"), int)}
    both = f.get("check_id") == "document_http_error_both"
    side = "local" if both or (code.get("local", 0) >= 400 and code.get("live", 0) < 400) else "live"
    runs = data.runs(f)
    step = _page_step(f, side, runs[side])
    cited = next((str(e.get("ref", "")) for e in f.get("evidence", []) if e.get("side") == side), "")
    url = (step.final_url or step.args.get("value", "")) if step else cited
    look = log_entry(side, url or cited, data.site(side), step)
    where: Phrase = (f"step {step.index + 1}, ", step_text(step), ", ") if step else ("the same page ",)
    if both:
        return Advice(look, ("Whether both sides fail for the same reason.",),
                      (RETEST, ": ", *where, "should no longer return a server error on either side.", *_route_note(data)))
    good, bad = code.get(OTHER[side]), code.get(side, 0)
    failed = "failed" if bad >= 500 or not bad else "answered like this"
    saw: Phrase = (f"Why the server {failed}. The run only saw its answer, ", Code(f"HTTP {bad}"), ".") if bad else (f"Why the server {failed}.",)
    if bad in (404, 410):  # the answer says it: nothing is served there
        look, saw = (f"Check that {side} has a page at ", Code(url_text(url, data.site(side))), ". ", *look), ()
    answer: Phrase = ("return ", Code(f"HTTP {good}")) if good else ("load",)
    return Advice(look, saw, (RETEST, ": ", *where, "should ", *answer, f" on {side}{_then_runs(runs[side], data)}.", *_route_note(data)))


def _first_load(f: dict[str, Any], data: RunData) -> Advice:
    return first_load_advice(data.runs(f)["live"], data)


def first_load_advice(run: Run | None, data: RunData) -> Advice:
    step = run.steps[0] if run and run.steps else None
    path = Code(f"GET {url_text(step.final_url or step.args.get('value', '') if step else '', data.site('live'))}")
    before: Phrase = (" just before ", Code(utc(step.responded_at)), ", when the retry was answered,") if step and step.responded_at else ()
    return Advice((f"Open {LOGS['live']}", *before, " and find the first ", path, "."),
                  ("Why the first load failed. That the retry loaded does not explain it.",),
                  (RETEST, ": the first live load should work without the retry."))


def _result_step(runs: dict[str, Run | None], side: str) -> StepResult | None:
    """The step that shows the interaction worked: the one that failed, or the last one that reads the page."""
    stopped = failed_step(runs[side])
    if stopped and stopped.kind in READS_PAGE:
        return stopped
    longest = max((r.steps for r in runs.values() if r), key=len, default=[])
    return next((s for s in reversed(longest) if s.kind in READS_PAGE), None)


def _crash(f: dict[str, Any], data: RunData) -> Advice:
    """An uncaught error on a page that did load."""
    runs, live = data.runs(f), data.runs(f)["live"]
    detail = next((str(e.get("detail", "")) for e in f.get("evidence", [])), "")
    error = next((e for e in live.page_errors if e[:500] == detail), detail) if live else detail
    top, stopped = stack_top(live, error) if live else None, failed_step(live)
    if top:
        function, script, place = top
        look: Phrase = ("Start at ", Code(f"{url_text(script, data.site('live'))}:{place}"), *((" in ", Code(function)) if function else ()),
                        ", the top of the stack logged with this error.")
    else:
        steps = live.steps if live else []
        again: Phrase = ("Open ", Code(step_target(steps[0]))) if len(steps) == 1 else ("Repeat the flow",)
        if stopped and len(steps) > 1:
            again = (f"Repeat steps 1–{stopped.index + 1}",)
        look = (*again, " on live with the browser console open. It shows the file and line; this run recorded only the message.")
    unknown = ("What caused the error" + (f", and whether it is why step {stopped.index + 1} failed" if stopped else "") + ".",)
    shows = _result_step(runs, "live")
    if shows:
        verify: Phrase = (RETEST, f": the error should be gone and step {shows.index + 1}, ", step_text(shows), ", should pass on live. ", Code("HTTP 200"), " alone is not enough.")
    elif data.quick:
        verify = (RETEST, ": the error should be gone. ", Code("HTTP 200"), " alone is not enough.")
    else:
        verify = (RETEST, ": the error should be gone. This flow never checks what the page shows, so add an ", Code("expect_text"), " step for the result.")
    return Advice(look, unknown, verify)


def _request(f: dict[str, Any], data: RunData) -> Advice:
    """An API call or a file that live answered with an error, or not at all."""
    variant = data.about(f)
    row = next((r for e in f.get("evidence", []) if e.get("side") == "live" and (r := request_row(variant, e))), None) if variant else None
    if row is None:
        return Advice((first_sentence(f.get("suggested_fix")),) if f.get("check_id") != "request_failed" else ())
    live, run = row["live"], variant["runs"]["live"]
    host, own = urlsplit(live.url).netloc, urlsplit(run.url).netloc
    if live.status is None:
        page = failed_step(run)
        known = open_error(live.failure) or (open_error(page.error) if page and page.kind == "goto" else "")
        words = NO_ANSWER.get(known)
        look: Phrase = (words[0], Code(host), words[1]) if words else ()
        return Advice(look, ("Why there was no answer. The run only recorded ", Code(live.failure), "."),
                      (RETEST, ": ", Code(request_text(live, run)), " should get an answer on live."))
    if f.get("check_id") == "resource_failed_live":
        look = (first_sentence(f.get("suggested_fix")),)
    else:
        look = (f"Open {LOGS['live']} and find " if host == own else "Open the logs of ", *(() if host == own else (Code(host), " and find ")),
                Code(f"{live.method} {url_text(live.url, live.url)}"), ".")
    good = row["local"].status if row["local"] is not None and (row["local"].status or 500) < 400 else None
    answer: Phrase = ("return ", Code(f"HTTP {good}")) if good else ("succeed",)
    return Advice(look, ("Why the request failed. The run only saw its answer, ", Code(f"HTTP {live.status}"), "."),
                  (RETEST, ": ", Code(request_text(live, run)), " should ", *answer, " on live", *and_step(run), "."))


def _step_failed(f: dict[str, Any], data: RunData) -> Advice:
    side, variant = next((e.get("side", "live") for e in f.get("evidence", [])), "live"), data.about(f)
    run = variant["runs"][side] if variant else None
    step = failed_step(run)
    if step is None:
        return Advice((re.split(r"[;.]", str(f.get("suggested_fix", "")), maxsplit=1)[0] + ".",))
    if row := failed_page(variant, side):
        page = row[side]
        loaded = next((s for s in reversed(run.steps) if s.responded_at), None)
        after: Phrase = (" after ", Code(utc(loaded.responded_at)), f", when step {loaded.index + 1} loaded") if loaded else ()
        look: Phrase = (f"Open {LOGS[side]} and find ", Code(request_text(page, run)), *after, ".")
        good: Phrase = ("return ", Code(f"HTTP {row[OTHER[side]].status}")) if row[OTHER[side]] is not None and row[OTHER[side]].status else ("succeed",)
        return Advice(look, (f"Why the server {'failed' if page.status >= 500 else 'answered like this'}, and whether that is the only reason step {step.index + 1} failed.",),
                      (RETEST, ": ", Code(request_text(page, run)), " should ", *good, f" on {side}", *and_step(run), "."))
    shot = Link("failure screenshot", f"steps#shot-{variant['name']}-{side}-failure") if "failure" in run.screenshots else None
    by_hand = f"repeat steps 1–{step.index + 1} by hand on {side}." if step.index else f"open {step_target(step)} by hand on {side}."
    look = ("Look at the ", shot, f", then {by_hand}") if shot else (by_hand[0].upper() + by_hand[1:],)
    return Advice(look, ("Why the step failed. The run only recorded the error above.",),
                  (RETEST, f": step {step.index + 1}, ", step_text(step), f", should pass on {side}{_then_runs(run, data)}."))


RULES: dict[str, Callable[[dict[str, Any], RunData], Advice]] = {
    "document_http_error": _page, "document_http_error_both": _page, "document_status_differs": _page, "live_first_load_failed": _first_load,
    "page_error_live": _crash, "wrong_api_host": wrong_host, "live_requests_localhost": localhost_request, "unexpected_api_host": built_host, "localhost_in_bundle": built_localhost,
    "http_error_status": _request, "resource_failed_live": _request, "request_failed": _request, "flow_step_failed": _step_failed,
}


def advice(f: dict[str, Any], data: RunData) -> Advice:
    of = f.get("check_id", "")
    if of in RULES:
        return RULES[of](f, data)
    if of in VAGUE:
        return Advice()
    fix = str(f.get("suggested_fix") or "") if of in IN_FULL else first_sentence(f.get("suggested_fix"))
    return Advice((fix,) if fix else ())
