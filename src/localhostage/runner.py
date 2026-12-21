from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Response, expect, sync_playwright

from localhostage.capture import ConsoleRecord, Recorder, RequestRecord
from localhostage.flow import Flow, Step, Variant, expand_steps
from localhostage.startup_retry import Attempt, goto_with_retry

STEP_TIMEOUT_MS = 10_000
SETTLE_TIMEOUT_MS = 2_000
RUN_FILE = "run.json"


@dataclass
class StepResult:
    index: int  # 0-based, as stored in run.json; messages show index + 1
    kind: str
    args: dict[str, str]
    ok: bool
    error: str = ""
    # goto steps only: the main document's final status and URL, after redirects.
    # Both have defaults so run.json files written before these fields still load.
    status: int | None = None
    final_url: str = ""
    # to find the request in server logs: when the response arrived (UTC, ends in Z)
    # and the final response's x-request-id header, if it had one
    responded_at: str = ""
    request_id: str = ""
    # redirects before the final response, oldest first: [{"url": ..., "status": 301}, ...]
    redirects: list[dict[str, Any]] = field(default_factory=list)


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
    # the first live page load, one entry per try; empty unless the startup retry was on
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)


def _first_line(e: Exception) -> str:
    # Playwright errors carry a long call log after the first line
    return (str(e).strip().splitlines() or [type(e).__name__])[0]


def _goto(page: Page, url: str) -> Response | None:
    # Chromium aborts a load with ERR_NETWORK_CHANGED when the OS reports a
    # network change (seen on Windows). It says nothing about the server, so retry once.
    try:
        return page.goto(url)
    except PlaywrightError as e:
        if "ERR_NETWORK_CHANGED" not in str(e):
            raise
        return page.goto(url)


def _cancel_navigation(page: Page) -> None:
    try:
        page.goto("about:blank")  # makes no network request
    except PlaywrightError:
        pass  # the retry will report whatever is still wrong


def _expect_text(page: Page, selector: str, text: str, timeout_ms: float) -> None:
    target = page.locator(selector).first
    try:
        expect(target).to_contain_text(text, timeout=timeout_ms, use_inner_text=True)
    except AssertionError:
        try:
            actual = target.inner_text(timeout=1000).strip()
        except PlaywrightError:
            raise ValueError(f"expected {selector} to contain {text!r}, but {selector} was not found") from None
        raise ValueError(f"expected {selector} to contain {text!r}, found {actual[:200]!r}") from None


def _do_step(
    page: Page, step: Step, base_url: str, captures: dict[str, str], timeout_ms: float = STEP_TIMEOUT_MS,
    attempts: list[Attempt] | None = None,
) -> Response | None:
    """Run one step. A goto returns the main document's response (the last one after redirects)."""
    a = step.args
    if step.kind == "goto":
        # urljoin leaves an absolute goto alone and puts "/x" on the url's origin
        target = urljoin(base_url.rstrip("/") + "/", a["value"])
        if attempts is not None:
            return goto_with_retry(lambda: _goto(page, target), attempts, lambda: _cancel_navigation(page))
        return _goto(page, target)
    elif step.kind == "fill":
        page.fill(a["selector"], a["value"])
    elif step.kind == "click":
        page.click(a["value"])
    elif step.kind == "wait_for":
        page.wait_for_selector(a["value"])
    elif step.kind == "capture":
        captures[a["name"]] = page.inner_text(a["selector"]).strip()
    elif step.kind == "press":
        page.press(a["selector"], a["key"])
    elif step.kind == "expect_text":
        _expect_text(page, a["selector"], a["text"], timeout_ms)
    else:
        raise ValueError(f"Unknown step '{step.kind}'.")
    return None


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _responded_at(response: Response) -> str:
    # startTime is epoch ms and responseStart is ms after it (-1 when unknown).
    # goto itself returns only after the load event, which can be much later.
    timing = response.request.timing
    if timing.get("startTime", 0) > 0 and timing.get("responseStart", -1) >= 0:
        ms = timing["startTime"] + timing["responseStart"]
        return _utc_text(datetime.fromtimestamp(ms / 1000, timezone.utc))
    return _utc_text(datetime.now(timezone.utc))


def _redirect_chain(response: Response) -> list[dict[str, Any]]:
    chain = []
    request = response.request.redirected_from
    while request is not None:
        hop = request.response()
        chain.append({"url": request.url, "status": hop.status if hop else None})
        request = request.redirected_from
    return chain[::-1]


def _goto_result(i: int, step: Step, response: Response | None) -> StepResult:
    """A goto that got an answer records it. A 5xx answer is a server error page, so the step fails:
    later steps would only wait on that page until they time out."""
    result = StepResult(i, step.kind, step.args, True)
    if response is not None:
        result.status, result.final_url = response.status, response.url
        result.responded_at = _responded_at(response)
        result.request_id = response.header_value("x-request-id") or ""
        result.redirects = _redirect_chain(response)
        if response.status >= 500:
            result.ok = False
            result.error = f"HTTP {response.status} from {response.url}"
    return result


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
            attempts=[Attempt(**a) for a in d.get("attempts", [])],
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
    url: str, flow: Flow, variant: Variant, out_dir: str | Path, timeout_ms: int = STEP_TIMEOUT_MS,
    retry_first_goto: bool = False,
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
                    # only the first goto may be retried; later steps and gotos run once
                    retry = run.attempts if retry_first_goto and not any(s.kind == "goto" for s in run.steps) else None
                    response = _do_step(page, step, url, run.captures, timeout_ms, retry)
                except (PlaywrightError, ValueError) as e:
                    run.steps.append(StepResult(i, step.kind, step.args, False, _first_line(e)))
                    _screenshot(page, out, "failure", run)
                    break  # later steps depend on this one
                if step.kind == "goto":
                    result = _goto_result(i, step, response)
                else:
                    result = StepResult(i, step.kind, step.args, True)
                run.steps.append(result)
                if not result.ok:
                    _screenshot(page, out, "failure", run)
                    break  # a server error page: the steps after it depend on the real page
            _settle(page)
            _screenshot(page, out, "final", run)
            run.requests = recorder.requests
            run.console = recorder.console
            run.page_errors = recorder.page_errors
        finally:
            browser.close()
    save_run(run, out)
    return run
