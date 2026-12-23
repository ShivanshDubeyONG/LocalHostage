"""The answers a finding gets on the run pages, and the words they share."""
from __future__ import annotations

from dataclasses import dataclass

from localhostage.dashboard.evidence_links import failed_step
from localhostage.dashboard.run_words import Link, Phrase, step_text
from localhostage.runner import Run

RETEST = Link("Retest", "retest")
FIXED: Phrase = (RETEST, ": every step should run, and this finding should be listed as fixed.")
ROUTE_ONLY: Phrase = (" That shows the page opens. It does not test what the page does.",)


@dataclass
class Advice:
    look: Phrase = ()
    unknown: Phrase = ()
    verify: Phrase = FIXED


def and_step(run: Run | None) -> Phrase:
    step = failed_step(run)
    return (f", and step {step.index + 1}, ", step_text(step), ", should pass") if step else ()
