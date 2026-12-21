"""Opt-in live startup retry: fake gotos for the rules, real Chromium and a flaky local site for the behaviour."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Iterator

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from localhostage import cli, startup_retry
from localhostage.flow import DEFAULT_VARIANT, Flow, Step, Variant
from localhostage.pair import run_dir
from localhostage.runner import load_run, run_flow
from localhostage.startup_retry import Attempt, goto_with_retry
from tests.flaky_site import FlakySite


@pytest.fixture(autouse=True)
def short_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startup_retry, "RETRY_DELAY_S", 0.05)


def fake_goto(*outcomes: int | str) -> tuple[Callable[[], object], list[int]]:
    """A goto that answers with each status in turn, or raises a Playwright timeout for "timeout"."""
    calls: list[int] = []

    def goto() -> object:
        out = outcomes[len(calls)]
        calls.append(1)
        if out == "timeout":
            raise PlaywrightTimeout("Page.goto: Timeout 1000ms exceeded.")
        return SimpleNamespace(status=out)

    return goto, calls


@pytest.mark.parametrize("first", ["timeout", 502, 503, 504])
def test_eligible_first_failure_is_retried_exactly_once(first: int | str) -> None:
    goto, calls = fake_goto(first, 200)
    attempts: list[Attempt] = []
    response = goto_with_retry(goto, attempts)
    assert response.status == 200 and len(calls) == 2
    assert [a.number for a in attempts] == [1, 2]
    assert attempts[0].outcome == ("timeout" if first == "timeout" else "http_error")
    assert attempts[0].status == (None if first == "timeout" else first)
    assert attempts[1].outcome == "ok" and attempts[1].status == 200


@pytest.mark.parametrize("status", [429, 500, 404, 200, 301])
def test_other_first_results_are_not_retried(status: int) -> None:
    goto, calls = fake_goto(status, 200)
    attempts: list[Attempt] = []
    assert goto_with_retry(goto, attempts).status == status
    assert len(calls) == 1 and len(attempts) == 1


def test_a_second_eligible_failure_is_not_retried_again() -> None:
    goto, calls = fake_goto(503, 503, 200)
    attempts: list[Attempt] = []
    assert goto_with_retry(goto, attempts).status == 503
    assert len(calls) == 2 and [a.status for a in attempts] == [503, 503]


def test_a_persistent_timeout_raises_the_second_error_and_keeps_both_attempts() -> None:
    goto, calls = fake_goto("timeout", "timeout")
    attempts: list[Attempt] = []
    with pytest.raises(PlaywrightTimeout):
        goto_with_retry(goto, attempts)
    assert len(calls) == 2 and [a.outcome for a in attempts] == ["timeout", "timeout"]


def test_other_browser_errors_are_not_retried() -> None:
    calls: list[int] = []

    def goto() -> object:
        calls.append(1)
        raise ValueError("net::ERR_CONNECTION_REFUSED")

    attempts: list[Attempt] = []
    with pytest.raises(ValueError):
        goto_with_retry(goto, attempts)
    assert len(calls) == 1 and [a.outcome for a in attempts] == ["error"]


# ---- real Chromium against a local site ----

FLOW = Flow(name="startup", steps=[Step("goto", {"value": "/"})], variants=[Variant(DEFAULT_VARIANT)])


@pytest.fixture
def sites() -> Iterator[Callable[..., FlakySite]]:
    made: list[FlakySite] = []

    def make(script: list[str] | None = None, after: str = "200") -> FlakySite:
        site = FlakySite(script, after).start()
        made.append(site)
        return site

    yield make
    for site in made:
        site.stop()


def root_hits(site: FlakySite) -> int:
    return sum(1 for h in site.hits if h.path == "/")


@pytest.mark.browser
@pytest.mark.parametrize("first", ["503", "502", "504", "429", "500", "hang"])
def test_default_run_never_retries(tmp_path: Path, sites: Callable[..., FlakySite], first: str) -> None:
    site = sites([first])
    run = run_flow(site.url, FLOW, FLOW.variants[0], tmp_path / "a", timeout_ms=500)
    assert root_hits(site) == 1
    assert run.attempts == []
    assert "attempts" in json.loads((tmp_path / "a" / "run.json").read_text(encoding="utf-8"))


@pytest.mark.browser
@pytest.mark.parametrize("status", ["429", "500"])
def test_429_and_500_are_not_retried_even_when_asked(tmp_path: Path, sites: Callable[..., FlakySite], status: str) -> None:
    site = sites([status], after="200")
    run = run_flow(site.url, FLOW, FLOW.variants[0], tmp_path / "a", timeout_ms=500, retry_first_goto=True)
    assert root_hits(site) == 1
    assert [(a.number, a.outcome, a.status) for a in run.attempts] == [(1, "http_error", int(status))]
    assert run.steps[0].status == int(status)


@pytest.mark.browser
@pytest.mark.parametrize("first", ["503", "502", "504", "hang"])
def test_recovery_keeps_the_first_failure(tmp_path: Path, sites: Callable[..., FlakySite], first: str) -> None:
    site = sites([first], after="200")
    run = run_flow(site.url, FLOW, FLOW.variants[0], tmp_path / "a", timeout_ms=500, retry_first_goto=True)
    assert root_hits(site) == 2
    first_attempt, second = run.attempts
    assert (first_attempt.number, second.number) == (1, 2)
    if first == "hang":
        assert (first_attempt.outcome, first_attempt.status) == ("timeout", None)
    else:
        assert (first_attempt.outcome, first_attempt.status) == ("http_error", int(first))
    assert (second.outcome, second.status) == ("ok", 200)
    assert run.ok and run.steps[0].status == 200
    assert all(r.url.startswith(site.url) for r in run.requests)  # cancelling the timed-out load added no request
    saved = load_run(tmp_path / "a")
    assert saved.attempts == run.attempts  # both attempts survive the round trip through run.json


@pytest.mark.browser
@pytest.mark.parametrize("first", ["503", "hang"])
def test_persistent_failure_keeps_both_attempts_and_fails(tmp_path: Path, sites: Callable[..., FlakySite], first: str) -> None:
    site = sites([first, first], after="200")
    run = run_flow(site.url, FLOW, FLOW.variants[0], tmp_path / "a", timeout_ms=500, retry_first_goto=True)
    assert root_hits(site) == 2  # one retry, not a loop
    assert len(run.attempts) == 2 and all(a.outcome != "ok" for a in run.attempts)
    assert not run.ok
    if first == "503":
        assert [a.status for a in run.attempts] == [503, 503] and run.steps[0].status == 503
    else:
        assert [a.outcome for a in run.attempts] == ["timeout", "timeout"] and "Timeout" in run.steps[0].error


def test_run_files_without_attempts_still_load(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    data = {"url": "http://x", "variant": "default", "steps": [], "captures": {}, "requests": [], "console": [],
            "page_errors": [], "screenshots": {}}
    (folder / "run.json").write_text(json.dumps(data), encoding="utf-8")
    assert load_run(folder).attempts == []


# ---- Quick Check end to end ----

def quick(tmp_path: Path, local: FlakySite, live: FlakySite, *extra: str) -> int:
    return cli.main(["check", "--local", local.url, "--live", live.url, "--out", str(tmp_path / "runs"),
                     "--timeout", "1", *extra])


def only_run(tmp_path: Path) -> Path:
    return sorted((tmp_path / "runs").glob("2*"))[-1]


@pytest.mark.browser
def test_quick_check_browser_goes_first_and_only_live_is_retried(
    tmp_path: Path, sites: Callable[..., FlakySite], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    local, live = sites(), sites(["503"], after="200")
    quick(tmp_path, local, live, "--retry-live-once")
    # no preflight: the first request live ever saw came from the browser, the scan (httpx) came after it
    agents = [h.user_agent for h in live.hits if h.path == "/"]
    assert "Chrome" in agents[0] and "Chrome" in agents[1]
    assert any("python-httpx" in a for a in agents[2:])
    assert not any("python-httpx" in a for a in agents[:2])
    assert root_hits(local) == 1  # localhost was not rerun
    live_run = load_run(run_dir(only_run(tmp_path), DEFAULT_VARIANT, "live"))
    local_run = load_run(run_dir(only_run(tmp_path), DEFAULT_VARIANT, "local"))
    assert [a.status for a in live_run.attempts] == [503, 200]
    assert local_run.attempts == []  # local is never retried, so it records no attempts
    assert len([s for s in live_run.steps]) == 1  # the retry is not a replayed step


@pytest.mark.browser
def test_quick_check_without_the_flag_does_not_retry(tmp_path: Path, sites: Callable[..., FlakySite],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    # without the flag the scan goes first and takes the first scripted 503; the browser gets the second
    local, live = sites(), sites(["503", "503"], after="200")
    assert quick(tmp_path, local, live) == 1
    chrome = [h for h in live.hits if h.path == "/" and "Chrome" in h.user_agent]
    assert len(chrome) == 1
    assert load_run(run_dir(only_run(tmp_path), DEFAULT_VARIANT, "live")).attempts == []


def test_flag_is_rejected_for_a_saved_flow(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", "--config", "x.yaml", "--retry-live-once"]) == 2
    assert "--retry-live-once only works with --local and --live" in capsys.readouterr().err
