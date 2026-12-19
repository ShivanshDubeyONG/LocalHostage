from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from localhostage.flow import Flow, Step, Variant, expand_steps

STEP_TIMEOUT_MS = 10_000


@dataclass
class StepResult:
    index: int
    kind: str
    args: dict[str, str]
    ok: bool
    error: str = ""


@dataclass
class Run:
    url: str
    variant: str
    steps: list[StepResult] = field(default_factory=list)
    captures: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)


def _first_line(e: Exception) -> str:
    # Playwright errors carry a long call log after the first line
    return (str(e).strip().splitlines() or [type(e).__name__])[0]


def _do_step(page: Page, step: Step, base_url: str, captures: dict[str, str]) -> None:
    a = step.args
    if step.kind == "goto":
        # urljoin leaves an absolute goto alone and puts "/x" on the url's origin
        page.goto(urljoin(base_url.rstrip("/") + "/", a["value"]))
    elif step.kind == "fill":
        page.fill(a["selector"], a["value"])
    elif step.kind == "click":
        page.click(a["value"])
    elif step.kind == "wait_for":
        page.wait_for_selector(a["value"])
    elif step.kind == "capture":
        captures[a["name"]] = page.inner_text(a["selector"]).strip()
    else:
        raise ValueError(f"Unknown step '{step.kind}'.")


def run_flow(url: str, flow: Flow, variant: Variant, out_dir: str | Path) -> Run:
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    run = Run(url=url, variant=variant.name)
    steps = expand_steps(flow, variant)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(STEP_TIMEOUT_MS)
            for i, step in enumerate(steps):
                try:
                    _do_step(page, step, url, run.captures)
                except (PlaywrightError, ValueError) as e:
                    run.steps.append(StepResult(i, step.kind, step.args, False, _first_line(e)))
                    break  # later steps depend on this one
                run.steps.append(StepResult(i, step.kind, step.args, True))
        finally:
            browser.close()
    return run
