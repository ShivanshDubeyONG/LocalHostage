"""What the Overview builders read (one run: report.json plus run.json for each variant and side) and what they fill in."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from localhostage.dashboard.evidence_links import failed_step, step_anchor
from localhostage.dashboard.run_words import Phrase
from localhostage.run_label import kind
from localhostage.runner import Run
from localhostage.startup_recovery import FAILED_AGAIN, RECOVERED

SIDES = ("local", "live")
OTHER = {"local": "live", "live": "local"}
NO_RUNS: dict[str, Run | None] = {"local": None, "live": None}


@dataclass
class RunData:
    report: dict[str, Any]
    variants: list[dict[str, Any]]
    planned: int
    retried: dict[str, str]  # variant -> recovered / failed_again, only when a retry ran

    def about(self, finding: dict[str, Any]) -> dict[str, Any] | None:
        """The first variant a finding is about."""
        return next((v for v in self.variants if v["name"] in finding["variants"]), None)

    def runs(self, finding: dict[str, Any]) -> dict[str, Run | None]:
        variant = self.about(finding)
        return variant["runs"] if variant else NO_RUNS

    def site(self, side: str) -> str:
        return str(self.report["config"].get(f"{side}_url") or "")

    @property
    def quick(self) -> bool:
        return kind(self.report) == "route"


def run_data(report: dict[str, Any], variants: list[dict[str, Any]], scope: dict[str, Any] | None, startup: list[dict[str, Any]] | None) -> RunData:
    longest = max((len(r.steps) for v in variants for r in v["runs"].values() if r), default=0)
    planned = scope.get("planned_steps") if scope else 0
    return RunData(report, variants, max(longest, planned if isinstance(planned, int) else 0),
                   {v["variant"]: v["result"] for v in startup or [] if v["result"] in (RECOVERED, FAILED_AGAIN)})


@dataclass
class Result:
    """The top of Overview: what failed, where to look first, and how to see that it is fixed."""
    title: Phrase
    facts: list[Phrase] = field(default_factory=list)
    detail: str = ""  # an exact error, or a sentence of the finding
    detail_is_code: bool = False
    link: str = ""
    link_text: str = ""
    look: Phrase = ()
    unknown: Phrase = ()  # what the evidence cannot tell
    missing: Phrase = ()  # what a blocked or incomplete run never recorded
    unchecked: Phrase = ()  # what a pass is not a pass of
    verify: Phrase = ()
    variants: list[str] = field(default_factory=list)
    finding: dict[str, Any] | None = None
    row: dict[str, Any] | None = None  # the request this is about, when no step owns it
    recorded: list[dict[str, Any]] = field(default_factory=list)  # evidence the lines above do not already give in full
    summary: str = ""

    @property
    def answers(self) -> list[tuple[str, Phrase]]:
        rows = (("Look first", self.look), ("Not known", self.unknown), ("Missing", self.missing),
                ("Not checked", self.unchecked), ("Verify the fix", self.verify))
        return [(label, text) for label, text in rows if text]


def step_link(name: str, side: str, run: Run | None) -> dict[str, str]:
    step = failed_step(run)
    return {"link": f"steps#{step_anchor(name, side, step.index)}", "link_text": "View failed step"} if step else {}


def facts(*said: Phrase | str) -> list[Phrase]:
    """The facts that apply; an empty one was not recorded."""
    return [(f,) if isinstance(f, str) else f for f in said if f]
