"""The answer at the top of Overview: what happened, on which side, and where the evidence is.

It only rewords what report.json and run.json recorded. A cause is never guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from localhostage.dashboard.evidence_links import failed_step, request_row, step_anchor
from localhostage.dashboard.run_words import Code, Phrase, cut, not_run_text, request_text, short_route, step_error, step_target, stopped_text
from localhostage.report_view import SERIOUS
from localhostage.run_label import kind
from localhostage.runner import Run
from localhostage.startup_recovery import FAILED_AGAIN, RECOVERED

SIDES = ("local", "live")
OTHER = {"local": "live", "live": "local"}
BROWSER_CHECKS = {"page_error_live": "JavaScript error", "console_error_live": "Console error"}


@dataclass
class Result:
    title: Phrase
    facts: list[Phrase] = field(default_factory=list)
    detail: str = ""  # an exact error, or a sentence of the finding
    detail_is_code: bool = False
    action: str = ""
    link: str = ""
    link_text: str = ""
    variants: list[str] = field(default_factory=list)
    finding: dict[str, Any] | None = None
    recorded: list[dict[str, Any]] = field(default_factory=list)  # evidence the lines above do not already give in full
    summary: str = ""


@dataclass
class RunData:
    """What every builder below reads."""
    report: dict[str, Any]
    variants: list[dict[str, Any]]
    planned: int
    retried: dict[str, str]  # variant -> recovered / failed_again, only when a retry ran

    def runs(self, name: str) -> dict[str, Run | None]:
        return next((v["runs"] for v in self.variants if v["name"] == name), {"local": None, "live": None})


def step_link(name: str, side: str, run: Run | None) -> dict[str, str]:
    step = failed_step(run)
    return {"link": f"steps#{step_anchor(name, side, step.index)}", "link_text": "View failed step"} if step else {}


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=\.)\s", str(text).strip(), maxsplit=1)[0]


def _facts(*facts: Phrase | str) -> list[Phrase]:
    return [(f,) if isinstance(f, str) else f for f in facts if f]


def _page_status(f: dict[str, Any], data: RunData) -> Result | None:
    """Document findings: they carry the status of both sides."""
    code = {e.get("side"): e.get("status") for e in f.get("evidence", []) if isinstance(e.get("status"), int)}
    bad = [s for s in ("live", "local") if code.get(s, 0) >= 400]
    if not bad or not f["variants"]:
        return None
    name, side = f["variants"][0], bad[0]
    runs = data.runs(name)
    status, stopped = Code(f"HTTP {code[side]}"), [stopped_text(s, runs[s]) for s in bad]
    at = next((e["step_index"] for e in f["evidence"] if isinstance(e.get("step_index"), int)), None)
    step = next((s for s in runs[side].steps if s.index == at), None) if runs[side] else None
    where = (" for ", Code(step_target(step))) if step and kind(data.report) != "route" else ()  # a Quick Check has it as its title
    if len(bad) == 2:
        same = code["local"] == code["live"]
        title = ("Both sides returned ", status, *where) if same else ("Local returned ", Code(f"HTTP {code['local']}"), ", live returned ", status, *where)
        facts = _facts(*(["Both stopped at step " + stopped[0].rsplit(" ", 1)[1]] if all(stopped) else []), "Not a difference between local and live")
        action = _first_sentence(f.get("suggested_fix", ""))
    else:
        good = OTHER[side]
        title = (f"{side.capitalize()} returned ", status, *where)
        facts = _facts((f"{good.capitalize()} returned ", Code(f"HTTP {code[good]}")) if good in code else "", stopped[0],
                       not_run_text(side, runs[side], data.planned))
        action = f"Check the {side} server logs for this request." if code[side] >= 500 else _first_sentence(f.get("suggested_fix", ""))
    if data.retried.get(name) == FAILED_AGAIN and "live" in bad:
        facts += _facts("The one retry failed too")
    link = step_link(name, side, runs[side]) or {"link": next((e.get("link", "") for e in f["evidence"] if e.get("side") == side), ""),
                                                  "link_text": "View step"}
    return Result(title, facts, action=action, **link)


def _loaded(runs: dict[str, Run | None]) -> Phrase | str:
    """'Both sides returned HTTP 200', when every page of the flow did."""
    codes = {s.status for run in runs.values() if run for s in run.steps if s.kind == "goto"}
    return ("Both sides returned ", Code(f"HTTP {codes.pop()}")) if all(runs.values()) and len(codes) == 1 and None not in codes else ""


def _browser_error(f: dict[str, Any], data: RunData) -> Result | None:
    """A live-only page or console error leads with the error itself."""
    first = next((e for e in f.get("evidence", []) if e.get("detail")), None)
    if first is None:
        return None
    runs = data.runs(f["variants"][0]) if f["variants"] else {}
    more = "Other errors were logged on live too" if len(f["evidence"]) > 1 else ""
    return Result((Code(cut(first["detail"], 200)),),
                  _facts(f"{BROWSER_CHECKS[f['check_id']]} on live, not on local", more, _loaded(runs)),
                  action=_first_sentence(f.get("suggested_fix", "")), link=first.get("link", ""), link_text="View live console")


def _step_failed(f: dict[str, Any], data: RunData) -> Result | None:
    side = next((e.get("side") for e in f.get("evidence", [])), None)
    runs = data.runs(f["variants"][0]) if f["variants"] else {}
    step = failed_step(runs.get(side))
    if step is None:
        return None
    other = runs[OTHER[side]]
    passed = other is not None and any(s.index == step.index and s.ok for s in other.steps)
    return Result((f"{side.capitalize()} failed at step {step.index + 1}: ", Code(f"{step.kind} {step_target(step)}".strip())),
                  _facts(f"{OTHER[side].capitalize()} passed it" if passed else "", not_run_text(side, runs[side], data.planned)),
                  detail=step_error(step), detail_is_code=True, action=_first_sentence(f.get("suggested_fix", "")),
                  **step_link(f["variants"][0], side, runs[side]))


def _first_load(f: dict[str, Any], data: RunData) -> Result | None:
    """The live page answered with an error first and loaded on the retry."""
    first = next((e for e in f.get("evidence", []) if isinstance(e.get("status"), int)), None)
    if first is None:
        return None
    live = data.runs(f["variants"][0])["live"] if f["variants"] else None
    loaded = next((s for s in live.steps if s.status is not None), None) if live else None
    return Result(("Live returned ", Code(f"HTTP {first['status']}"), " on its first load"),
                  _facts(("The one retry returned ", Code(f"HTTP {loaded.status}")) if loaded else "The one retry loaded",
                         "The first failure still counts"),
                  action="Check the live server logs for the first request.", link=first.get("link", ""), link_text="View failed request")


def _request_error(f: dict[str, Any], data: RunData) -> Result | None:
    """An API call or a file that came back with an error on live."""
    cited = next((e for e in f.get("evidence", []) if e.get("side") == "live" and e.get("link")), None)
    variant = next((v for v in data.variants if v["name"] in f["variants"]), None)
    row = request_row(variant, cited) if variant and cited else None
    if row is None or (row["live"].status or 0) < 400:
        return None
    live, local = row["live"], row["local"]
    fine = ("Local returned ", Code(f"HTTP {local.status}")) if local and local.status else "" if local else "Local did not request it"
    more = len({e.get("ref") for e in f["evidence"] if e.get("side") == "live"}) - 1
    return Result(("Live returned ", Code(f"HTTP {live.status}"), " for ", Code(request_text(live, variant["runs"]["live"]))),
                  _facts(fine, "Other requests failed too" if more > 0 else ""), action=_first_sentence(f.get("suggested_fix", "")),
                  link=cited["link"], link_text="View failed request")


BUILDERS: dict[str, Callable[[dict[str, Any], RunData], Result | None]] = {
    "document_http_error": _page_status, "document_http_error_both": _page_status, "document_status_differs": _page_status,
    "page_error_live": _browser_error, "console_error_live": _browser_error, "flow_step_failed": _step_failed,
    "live_first_load_failed": _first_load, "http_error_status": _request_error, "resource_failed_live": _request_error,
}


def finding_result(f: dict[str, Any], data: RunData) -> Result:
    build = BUILDERS.get(f.get("check_id", ""))
    made = build(f, data) if build else None
    if made is None:  # no wording of its own, or the run is from before these details were stored
        cited = next((e for e in f.get("evidence", []) if e.get("link")), {})
        made = Result((str(f.get("title") or f.get("check_id") or "Finding"),), detail=str(f.get("summary", "")),
                      action=_first_sentence(f.get("suggested_fix", "")), link=cited.get("link", ""),
                      link_text=f"View {cited['link_text']}" if cited else "")
        if f.get("check_id") == "document_http_error" and cited:  # its title says it all, the rest is full URLs
            made.detail, made.action = "", f"Check the {cited.get('side', 'live')} server logs for this request."
    made.finding = f
    made.variants = f["variants"] if len(data.variants) > 1 else []
    made.recorded = [e for e in f.get("evidence", []) if not isinstance(e.get("step_index"), int)]
    if f.get("check_id") in BROWSER_CHECKS and len(made.recorded) == 1:
        made.recorded = []
    elif build is not _page_status or made.facts == []:
        made.summary = "" if made.detail == f.get("summary") else str(f.get("summary", ""))
    return made


def clean_result(findings: list[dict[str, Any]], data: RunData, scope: dict[str, Any] | None) -> Result:
    """A pass says what it is a pass of, and no more."""
    quick = data.report.get("quick_check") if kind(data.report) == "route" else None
    where = (" on ", Code(short_route(str(quick["path"])))) if quick else (" on this flow",)
    summary = str(scope.get("summary") or "") if scope else ""
    facts = _facts(*summary.split(" · ")) if summary else _facts("This run is from before the checked scope was recorded")
    return Result(("No serious findings" if findings else "No findings", *where), facts, detail=str(scope.get("outside") or "") if scope else "")


def is_serious(finding: dict[str, Any]) -> bool:
    return finding.get("severity") in SERIOUS


def run_data(report: dict[str, Any], variants: list[dict[str, Any]], scope: dict[str, Any] | None, startup: list[dict[str, Any]] | None) -> RunData:
    longest = max((len(r.steps) for v in variants for r in v["runs"].values() if r), default=0)
    planned = scope.get("planned_steps") if scope else 0
    return RunData(report, variants, max(longest, planned if isinstance(planned, int) else 0),
                   {v["variant"]: v["result"] for v in startup or [] if v["result"] in (RECOVERED, FAILED_AGAIN)})

