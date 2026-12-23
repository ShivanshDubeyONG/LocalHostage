"""The answer at the top of Overview for a run that compared everything: its leading finding, or what it is a pass of."""
from __future__ import annotations

from typing import Any

from localhostage.dashboard.next_steps import advice
from localhostage.dashboard.run_data import Result, RunData, facts
from localhostage.dashboard.run_events import BROWSER_CHECKS
from localhostage.dashboard.run_findings import BUILDERS
from localhostage.dashboard.run_words import Code, Phrase, short_route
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


def clean_result(findings: list[dict[str, Any]], data: RunData, scope: dict[str, Any] | None) -> Result:
    """A pass says what it is a pass of, and no more."""
    where: Phrase = (" on ", Code(short_route(str(data.report["quick_check"]["path"])))) if data.quick else (" on this flow",)
    summary = str(scope.get("summary") or "") if scope else ""
    said = facts(*summary.split(" · ")) if summary else facts("This run is from before the checked scope was recorded")
    unchecked: Phrase = ()
    if data.quick:
        unchecked = ("Whether the page shows the right content, such as search results. A flow with an ", Code("expect_text"), " step checks that.")
    return Result(("No serious findings" if findings else "No findings", *where), said,
                  detail=str(scope.get("outside") or "") if scope else "", unchecked=unchecked)


def is_serious(finding: dict[str, Any]) -> bool:
    return finding.get("severity") in SERIOUS
