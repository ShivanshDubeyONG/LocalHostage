from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from localhostage.capture import ConsoleRecord, Recorder, RequestRecord
from localhostage.flow import Flow, Step, Variant, expand_steps

STEP_TIMEOUT_MS = 10_000
SETTLE_TIMEOUT_MS = 2_000
RUN_FILE = "run.json"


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
    requests: list[RequestRecord] = field(default_factory=list)
    console: list[ConsoleRecord] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    screenshots: dict[str, str] = field(default_factory=dict)  # name -> file in the run dir

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)


def _first_line(e: Exception) -> str:
    # Playwright errors carry a long call log after the first line
    return (str(e).strip().splitlines() or [type(e).__name__])[0]


def _goto(page: Page, url: str) -> None:
    # Chromium aborts a load with ERR_NETWORK_CHANGED when the OS reports a
    # network change (seen on Windows). It says nothing about the server, so retry once.
    try:
        page.goto(url)
    except PlaywrightError as e:
        if "ERR_NETWORK_CHANGED" not in str(e):
            raise
        page.goto(url)


def _do_step(page: Page, step: Step, base_url: str, captures: dict[str, str]) -> None:
    a = step.args
    if step.kind == "goto":
        # urljoin leaves an absolute goto alone and puts "/x" on the url's origin
        _goto(page, urljoin(base_url.rstrip("/") + "/", a["value"]))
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


def _screenshot(page: Page, out_dir: Path, name: str, run: Run) -> None:
    try:
        page.screenshot(path=str(out_dir / f"{name}.png"))
    except PlaywrightError:
        return  # page may be closed or crashed; the run is still reported
    run.screenshots[name] = f"{name}.png"


def save_run(run: Run, out_dir: str | Path) -> Path:
    path = Path(out_dir) / RUN_FILE
    path.write_text(json.dumps(asdict(run), indent=2), encoding="utf-8")
    return path


def load_run(path: str | Path) -> Run:
    p = Path(path)
    if p.is_dir():
        p = p / RUN_FILE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return Run(
            url=d["url"],
            variant=d["variant"],
            steps=[StepResult(**s) for s in d["steps"]],
            captures=d["captures"],
            requests=[RequestRecord(**r) for r in d["requests"]],
            console=[ConsoleRecord(**c) for c in d["console"]],
            page_errors=d["page_errors"],
            screenshots=d["screenshots"],
        )
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ValueError(f"Cannot read run file {p}: {e}. Run the flow again to recreate it.") from e


def _settle(page: Page) -> None:
    # Requests still in flight when the last step ends would be recorded without a status.
    try:
        page.wait_for_load_state("networkidle", timeout=SETTLE_TIMEOUT_MS)
    except PlaywrightError:
        pass  # a page that never goes idle (polling) is recorded as it is


def run_flow(
    url: str, flow: Flow, variant: Variant, out_dir: str | Path, timeout_ms: int = STEP_TIMEOUT_MS
) -> Run:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run = Run(url=url, variant=variant.name)
    steps = expand_steps(flow, variant)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(timeout_ms)
            recorder = Recorder()
            recorder.attach(page)
            for i, step in enumerate(steps):
                try:
                    _do_step(page, step, url, run.captures)
                except (PlaywrightError, ValueError) as e:
                    run.steps.append(StepResult(i, step.kind, step.args, False, _first_line(e)))
                    _screenshot(page, out, "failure", run)
                    break  # later steps depend on this one
                run.steps.append(StepResult(i, step.kind, step.args, True))
            _settle(page)
            _screenshot(page, out, "final", run)
            run.requests = recorder.requests
            run.console = recorder.console
            run.page_errors = recorder.page_errors
        finally:
            browser.close()
    save_run(run, out)
    return run
