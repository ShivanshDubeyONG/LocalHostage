"""The answer at the top of Overview for a run that compared everything: its leading finding, or what it is a pass of."""
from __future__ import annotations

from typing import Any

from localhostage.dashboard.next_steps import advice
from localhostage.dashboard.run_data import SIDES, Result, RunData, facts
from localhostage.dashboard.run_events import BROWSER_CHECKS
from localhostage.dashboard.run_findings import BUILDERS
from localhostage.dashboard.run_words import Code, Link, Phrase, count, completed_text, short_route
from localhostage.report_view import SERIOUS


def finding_result(f: dict[str, Any], data: RunData) -> Result:
    of = f.get("check_id", "")
    build = BUILDERS.get(of)
    made = build(f, data) if build else None
    if made is None:  # no wording of its own, or the run is from before these details were stored
        cited = next((e for e in f.get("evidence", []) if e.get("link")), {})
        # the title of a document error says it all; its summary is full URLs
        made = Result((str(f.get("title") or of or "Finding"),), detail="" if of == "document_http_error" else str(f.get("summary", "")),
                      link=cited.get("link", ""), link_text=f"View {cited['link_text']}" if cited else "")
    made.finding, next_step = f, advice(f, data)
    made.look, made.unknown, made.verify = next_step.look, next_step.unknown, next_step.verify
    made.variants = f["variants"] if len(data.variants) > 1 else []
    made.recorded = [e for e in f.get("evidence", []) if not isinstance(e.get("step_index"), int)]
    if of in BROWSER_CHECKS and [e.get("detail") for e in made.recorded] == ["".join(made.title)]:
        made.recorded = []
    elif not of.startswith("document_") or not made.facts:
        made.summary = "" if made.detail == f.get("summary") else str(f.get("summary", ""))
    return made


def _answers(data: RunData) -> list[Phrase]:
    """'Local 200' and 'Live 200' for a Quick Check, from the page each side ended on. Nothing for a run without that record."""
    said: list[Phrase] = []
    for side in SIDES:
        run = data.variants[0]["runs"][side] if data.variants else None
        status = next((s.status for s in reversed(run.steps) if s.status is not None), None) if run else None
        if status is None:
            return []
        said.append((f"{side.capitalize()} ", Code(str(status))))
    return said


def _skipped_scan(data: RunData) -> str:
    skipped = any(c.get("name") == "static scan" and c.get("state") == "skipped" for c in data.report.get("checks") or [] if isinstance(c, dict))
    return " The static scan did not run either." if skipped else ""


def clean_result(findings: list[dict[str, Any]], data: RunData, scope: dict[str, Any] | None) -> Result:
    """A pass says what it is a pass of, and what nobody looked at."""
    title: Phrase = ("No serious findings" if findings else "No differences found",)
    if data.quick:
        where = Code(short_route(str(data.report["quick_check"]["path"])))
        unchecked = "Other pages, signing in, anything behind a click, and whether this page shows the right content."
        return Result((*title, " on ", where), _answers(data), unchecked=(unchecked + _skipped_scan(data),))
    said = facts(completed_text("both sides", data.planned)) if data.planned else []
    unchecked = f"Anything outside the {count(data.planned, 'step')} of this flow." if data.planned else ""
    return Result((*title, " in this flow"), said, unchecked=(unchecked + _skipped_scan(data),) if unchecked else ())


def scope_line(scope: dict[str, Any] | None, variants: list[dict[str, Any]], passed: bool) -> list[Phrase]:
    """How much was looked at: '1 route checked', '0 interactions', and requests that have no partner on the other side."""
    if not scope or not scope.get("summary"):
        return facts("This run is from before the checked scope was recorded")
    alone = sum(len(v["one_side"]) for v in variants) if passed else 0  # after a failure they are only its consequence
    return [*facts(*(str(scope["summary"]).replace(" executed", "").split(" · "))), *([(Link(f"{count(alone, 'request')} on one side only", "requests"),)] if alone else [])]


def is_serious(finding: dict[str, Any]) -> bool:
    return finding.get("severity") in SERIOUS
