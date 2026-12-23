"""What failed, in the words of the evidence: one builder per kind of finding.

They only reword what report.json and run.json recorded, and return None when a run is too old to have it.
What to do about it is in next_steps.py.
"""
from __future__ import annotations

from typing import Any, Callable

from localhostage.capture import RequestRecord
from localhostage.dashboard.evidence_links import failed_step, request_row
from localhostage.dashboard.host_steps import built_file
from localhostage.dashboard.run_data import OTHER, Result, RunData, facts, step_link
from localhostage.dashboard.run_events import BROWSER_CHECKS, failed_page, named_hosts
from localhostage.dashboard.run_words import (Code, Phrase, cut, not_run_text, request_text, step_error, step_target, step_text, stop_fact, stopped_text,
                                              url_text)
from localhostage.run_label import open_error
from localhostage.runner import Run
from localhostage.startup_recovery import FAILED_AGAIN

Finding = dict[str, Any]


def _page_status(f: Finding, data: RunData) -> Result | None:
    """Document findings: they carry the status of both sides."""
    code = {e.get("side"): e.get("status") for e in f.get("evidence", []) if isinstance(e.get("status"), int)}
    bad = [s for s in ("live", "local") if code.get(s, 0) >= 400]
    if not bad or not f["variants"]:
        return None
    name, side, runs = f["variants"][0], bad[0], data.runs(f)
    status, stopped = Code(f"HTTP {code[side]}"), [stopped_text(s, runs[s]) for s in bad]
    at = next((e["step_index"] for e in f["evidence"] if isinstance(e.get("step_index"), int)), None)
    step = next((s for s in runs[side].steps if s.index == at), None) if runs[side] else None
    where = (" for ", Code(step_target(step))) if step and not data.quick else ()  # a Quick Check has it as its title
    if len(bad) == 2:
        same = code["local"] == code["live"]
        title = ("Both sides returned ", status, *where) if same else ("Local returned ", Code(f"HTTP {code['local']}"), ", live returned ", status, *where)
        said = facts("Both stopped at step " + stopped[0].rsplit(" ", 1)[1] if all(stopped) else "", "Not a difference between local and live")
    else:
        good = OTHER[side]
        title = (f"{side.capitalize()} returned ", status, *where)
        said = facts((f"{good.capitalize()} returned ", Code(f"HTTP {code[good]}")) if good in code else "", stopped[0],
                     not_run_text(side, runs[side], data.planned))
    if data.retried.get(name) == FAILED_AGAIN and "live" in bad:
        said += facts("The one retry failed too")
    link = step_link(name, side, runs[side]) or {"link": next((e.get("link", "") for e in f["evidence"] if e.get("side") == side), ""),
                                                  "link_text": "View step"}
    return Result(title, said, **link)


def _loaded(runs: dict[str, Run | None]) -> Phrase | str:
    """'Both sides returned HTTP 200', when every page of the flow did."""
    codes = {s.status for run in runs.values() if run for s in run.steps if s.kind == "goto"}
    return ("Both sides returned ", Code(f"HTTP {codes.pop()}")) if all(runs.values()) and len(codes) == 1 and None not in codes else ""


def _browser_error(f: Finding, data: RunData) -> Result | None:
    """A live-only page or console error leads with the error itself, and with the step that stopped when there is one."""
    first = next((e for e in f.get("evidence", []) if e.get("detail")), None)
    if first is None:
        return None
    runs = data.runs(f)
    more = "Other errors were logged on live too" if len(f["evidence"]) > 1 else ""
    return Result((Code(cut(first["detail"].split("\n", 1)[0], 200)),),
                  facts(f"{BROWSER_CHECKS[f['check_id']]} on live, not on local", more, _loaded(runs),
                        stop_fact(f["variants"][0], "live", runs["live"]) if f["variants"] else ""),
                  link=first.get("link", ""), link_text="View live console")


def _returned(side: str, row: dict[str, Any] | None) -> Phrase | str:
    r = row[side] if row else None
    return (f"{side.capitalize()} returned ", Code(f"HTTP {r.status}")) if r is not None and r.status else ""


def _step_failed(f: Finding, data: RunData) -> Result | None:
    side, runs = next((e.get("side") for e in f.get("evidence", [])), None), data.runs(f)
    step = failed_step(runs.get(side))
    if step is None:
        return None
    name, other, never_ran = f["variants"][0], runs[OTHER[side]], not_run_text(side, runs[side], data.planned)
    row = failed_page(data.about(f), side)
    if row is not None:  # a page the flow went to came back as an error; the step only waited on it
        return Result((f"{side.capitalize()} returned ", Code(f"HTTP {row[side].status}"), " for ", Code(request_text(row[side], runs[side]))),
                      facts(_returned(OTHER[side], row), stop_fact(name, side, runs[side]), never_ran),
                      row=row, link=f"requests#{row['anchor']}", link_text="View failed request")
    passed = other is not None and any(s.index == step.index and s.ok for s in other.steps)
    return Result((f"{side.capitalize()} failed at step {step.index + 1}: ", step_text(step)),
                  facts(f"{OTHER[side].capitalize()} passed it" if passed else "", never_ran),
                  detail=step_error(step), detail_is_code=True, **step_link(name, side, runs[side]))


def _first_load(f: Finding, data: RunData) -> Result | None:
    """The live page answered with an error first and loaded on the retry."""
    first = next((e for e in f.get("evidence", []) if isinstance(e.get("status"), int)), None)
    if first is None:
        return None
    live = data.runs(f)["live"]
    loaded = next((s for s in live.steps if s.status is not None), None) if live else None
    return Result(("Live returned ", Code(f"HTTP {first['status']}"), " on its first load"),
                  facts(("The one retry returned ", Code(f"HTTP {loaded.status}")) if loaded else "The one retry loaded", "The first failure still counts"),
                  link=first.get("link", ""), link_text="View failed request")


def _cited_row(f: Finding, data: RunData) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """(variant, request row, link) of the first live request a finding cites."""
    variant = data.about(f)
    cited = next((e for e in f.get("evidence", []) if e.get("side") == "live" and e.get("kind") == "request" and e.get("link")), None)
    row = request_row(variant, cited) if variant and cited else None
    return (variant, row, cited["link"]) if row else None


def _request_error(f: Finding, data: RunData) -> Result | None:
    """An API call or a file that live answered with an error, or did not answer."""
    found = _cited_row(f, data)
    if found is None or 0 < (found[1]["live"].status or 0) < 400:
        return None
    variant, row, link = found
    live, run, name = row["live"], variant["runs"]["live"], variant["name"]
    fine = _returned("local", row) if row["local"] else "Local did not request it"
    step = failed_step(run)
    if live.status is None and live.resource_type == "document" and step is not None and step.kind == "goto":  # a later page of the flow never opened
        return Result((f"Live did not open {step_target(step)} at step {step.index + 1}: {step_error(step)}",),
                      facts(fine, not_run_text("live", run, data.planned)), **step_link(name, "live", run))
    more = len({e.get("ref") for e in f["evidence"] if e.get("side") == "live"}) > 1
    said = facts(fine, "Other requests failed too" if more else "", stop_fact(name, "live", run))
    if live.status is None:
        title: Phrase = ("Live got no answer for ", Code(request_text(live, run)))
        known = open_error(live.failure)
        said = facts(known[0].upper() + known[1:] if known else (Code(live.failure),)) + said
    else:
        title = ("Live returned ", Code(f"HTTP {live.status}"), " for ", Code(request_text(live, run)))
    return Result(title, said, row=row, link=link, link_text="View failed request")


def _wrong_host(f: Finding, data: RunData) -> Result | None:
    """A request that went to another host than the one in the config."""
    expected, hosts, found = data.report["config"].get("expected_api_host"), sorted(named_hosts(f)), _cited_row(f, data)
    if not expected or not hosts or found is None:
        return None
    variant, row, link = found
    live = row["live"]
    return Result(("Live called ", Code(" and ".join(hosts)), ", not ", Code(expected)),
                  facts(("The request was ", Code(f"{live.method} {url_text(live.url, live.url)}")), _answer(live, data), stop_fact(variant["name"], "live", variant["runs"]["live"])),
                  row=row, link=link, link_text="View request")


def _localhost_request(f: Finding, data: RunData) -> Result | None:
    """The live page asked for an address on this machine, as the browser recorded it."""
    hosts, found = sorted(named_hosts(f)), _cited_row(f, data)
    if not hosts or found is None:
        return None
    variant, row, link = found
    live = row["live"]
    return Result(("Live called ", Code(" and ".join(hosts))),
                  facts(("The request was ", Code(f"{live.method} {url_text(live.url, live.url)}")), _answer(live, data), stop_fact(variant["name"], "live", variant["runs"]["live"])),
                  detail="For every other visitor that address is their own computer.", row=row, link=link, link_text="View request")


def _answer(live: RequestRecord, data: RunData) -> Phrase:
    cors = any(o.get("check_id") == "cors_blocked" and live.url in {e.get("ref") for e in o.get("evidence", [])} for o in data.report["findings"])
    if live.status:
        return "It answered ", Code(f"HTTP {live.status}")
    return ("The browser blocked the answer (CORS)",) if cors else ("It got no answer: ", Code(live.failure))


def _built_host(f: Finding, data: RunData) -> Result | None:
    """A host the scan read in a deployed script."""
    file = built_file(named_hosts(f), data)
    if not file:
        return None
    return Result((str(f.get("title")),), facts(("Found in ", Code(url_text(file, data.site("live"))))), detail=str(f.get("summary", "")))


BUILDERS: dict[str, Callable[[Finding, RunData], Result | None]] = {
    "document_http_error": _page_status, "document_http_error_both": _page_status, "document_status_differs": _page_status,
    "page_error_live": _browser_error, "console_error_live": _browser_error, "flow_step_failed": _step_failed,
    "live_first_load_failed": _first_load, "http_error_status": _request_error, "resource_failed_live": _request_error, "request_failed": _request_error,
    "wrong_api_host": _wrong_host, "live_requests_localhost": _localhost_request, "unexpected_api_host": _built_host, "localhost_in_bundle": _built_host,
}
