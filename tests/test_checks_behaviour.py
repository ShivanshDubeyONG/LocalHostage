from pathlib import Path

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.capture import RequestRecord
from localhostage.checks.behaviour import (
    check_fallback_signal,
    check_output_differs_from_local,
    check_same_output_for_different_inputs,
)
from localhostage.config import Config, FallbackSignal
from localhostage.flow import Flow, Step, Variant
from localhostage.models import Confidence, Severity
from localhostage.pair import RunPair, run_pair
from localhostage.runner import Run, StepResult


def run(variant: str, captures: dict[str, str], ok: bool = True, requests: list[RequestRecord] | None = None) -> Run:
    steps = [StepResult(0, "goto", {}, ok, "" if ok else "boom")]
    return Run(url="http://x", variant=variant, steps=steps, captures=captures, requests=requests or [])


def vpair(variant: str, local: str, live: str, **kw) -> RunPair:
    return RunPair(variant, run(variant, {"answer": local}, **kw), run(variant, {"answer": live}, **kw))


def config(**kw) -> Config:
    return Config(local_url="http://localhost:3000", live_url="https://app.example.com", flow="f.yaml", **kw)


def api_req(body: str = "", headers: dict[str, str] | None = None, truncated: bool = False) -> RequestRecord:
    return RequestRecord("GET", "https://api.example.com/answer", "fetch", 200,
                         headers=headers or {}, body_preview=body, body_truncated=truncated)


def live_pair(*requests: RequestRecord) -> RunPair:
    return RunPair("a", run("a", {}), run("a", {}, requests=list(requests)))


# same_output_for_different_inputs

def test_same_output_fires_when_live_is_identical_and_local_differs() -> None:
    pairs = [vpair("cats", "about cats", "I cannot help"), vpair("dogs", "about dogs", "I cannot help")]
    findings = check_same_output_for_different_inputs(pairs, config())
    assert [f.check_id for f in findings] == ["same_output_for_different_inputs"]
    assert findings[0].severity is Severity.HIGH
    assert {e.side for e in findings[0].evidence} == {"local", "live"}


def test_same_output_quiet_when_live_outputs_differ() -> None:
    pairs = [vpair("cats", "about cats", "live cats"), vpair("dogs", "about dogs", "live dogs")]
    assert check_same_output_for_different_inputs(pairs, config()) == []


def test_same_output_quiet_when_local_is_also_identical() -> None:
    pairs = [vpair("a", "same", "same"), vpair("b", "same", "same")]
    assert check_same_output_for_different_inputs(pairs, config()) == []


def test_same_output_skipped_for_single_variant_and_empty_list() -> None:
    assert check_same_output_for_different_inputs([vpair("only", "x", "y")], config()) == []
    assert check_same_output_for_different_inputs([], config()) == []


def test_same_output_ignores_variants_with_failed_steps_or_no_captures() -> None:
    pairs = [vpair("a", "one", "same"), vpair("b", "two", "same", ok=False)]
    assert check_same_output_for_different_inputs(pairs, config()) == []
    empty = RunPair("c", run("c", {}), run("c", {}))
    assert check_same_output_for_different_inputs([vpair("a", "one", "same"), empty], config()) == []


def test_same_output_compares_after_masks() -> None:
    # live texts differ only by a timestamp and a custom-masked id, so they count as identical
    pairs = [
        vpair("a", "A", "ok 2024-01-01T10:00:00Z id=12"),
        vpair("b", "B", "ok 2025-02-02T11:11:11Z id=99"),
    ]
    assert check_same_output_for_different_inputs(pairs, config(masks=[r"id=\d+"])) != []
    assert check_same_output_for_different_inputs(pairs, config()) == []  # id differs without the mask


def test_same_output_local_outputs_equal_after_masks_do_not_count_as_different() -> None:
    pairs = [vpair("a", "t 2024-01-01T10:00:00Z", "same"), vpair("b", "t 2025-05-05T01:02:03Z", "same")]
    assert check_same_output_for_different_inputs(pairs, config()) == []


# fallback_signal

HEADER = FallbackSignal("header", "x-fallback", "true")
FIELD = FallbackSignal("json_field", "mode", "fallback")


def test_fallback_signal_does_nothing_when_not_configured() -> None:
    p = live_pair(api_req('{"mode": "fallback"}', {"x-fallback": "true"}))
    assert check_fallback_signal(p, config()) == []


def test_fallback_signal_header_fires_and_is_case_insensitive_on_name() -> None:
    p = live_pair(api_req(headers={"x-fallback": "true"}))
    findings = check_fallback_signal(p, config(fallback_signal=FallbackSignal("header", "X-Fallback", "true")))
    assert [f.check_id for f in findings] == ["fallback_signal"]
    assert findings[0].evidence[0].kind == "request"


def test_fallback_signal_header_quiet_on_other_value_or_missing() -> None:
    cfg = config(fallback_signal=HEADER)
    assert check_fallback_signal(live_pair(api_req(headers={"x-fallback": "false"})), cfg) == []
    assert check_fallback_signal(live_pair(api_req(headers={})), cfg) == []


def test_fallback_signal_json_field_fires() -> None:
    p = live_pair(api_req('{"answer": "hi", "mode": "fallback"}'))
    assert [f.check_id for f in check_fallback_signal(p, config(fallback_signal=FIELD))] == ["fallback_signal"]


def test_fallback_signal_json_field_matches_booleans_as_json_text() -> None:
    cfg = config(fallback_signal=FallbackSignal("json_field", "fallback", "true"))
    assert check_fallback_signal(live_pair(api_req('{"fallback": true}')), cfg) != []
    assert check_fallback_signal(live_pair(api_req('{"fallback": false}')), cfg) == []


def test_fallback_signal_json_field_quiet_on_other_value_missing_field_bad_json_or_truncated() -> None:
    cfg = config(fallback_signal=FIELD)
    assert check_fallback_signal(live_pair(api_req('{"mode": "live"}')), cfg) == []
    assert check_fallback_signal(live_pair(api_req('{"other": 1}')), cfg) == []
    assert check_fallback_signal(live_pair(api_req("not json")), cfg) == []
    assert check_fallback_signal(live_pair(api_req('[{"mode": "fallback"}]')), cfg) == []
    assert check_fallback_signal(live_pair(api_req('{"mode": "fallback"}', truncated=True)), cfg) == []


def test_fallback_signal_only_looks_at_live() -> None:
    p = RunPair("a", run("a", {}, requests=[api_req('{"mode": "fallback"}')]), run("a", {}))
    assert check_fallback_signal(p, config(fallback_signal=FIELD)) == []


# output_differs_from_local

def test_output_differs_fires_low_confidence_info() -> None:
    findings = check_output_differs_from_local(vpair("a", "local text", "live text"), config())
    assert [f.check_id for f in findings] == ["output_differs_from_local"]
    assert findings[0].severity is Severity.INFO
    assert findings[0].confidence is Confidence.LOW
    assert [e.side for e in findings[0].evidence] == ["local", "live"]


def test_output_differs_quiet_when_equal_after_masks() -> None:
    p = vpair("a", "done 2024-01-01T10:00:00Z", "done 2025-06-06T09:09:09Z")
    assert check_output_differs_from_local(p, config()) == []
    p = vpair("a", "n=1", "n=2")
    assert check_output_differs_from_local(p, config()) != []
    assert check_output_differs_from_local(p, config(masks=[r"n=\d"])) == []


def test_output_differs_quiet_when_a_capture_is_missing_on_one_side() -> None:
    p = RunPair("a", run("a", {"answer": "x"}), run("a", {}))
    assert check_output_differs_from_local(p, config()) == []


def test_output_differs_skips_a_variant_that_did_not_finish() -> None:
    # live captured the error page heading before a later step failed
    p = RunPair("a", run("a", {"heading": "Stays"}), run("a", {"heading": "Server Error (500)"}, ok=False))
    assert check_output_differs_from_local(p, config()) == []


# real browser

@pytest.mark.browser
def test_behaviour_checks_on_a_real_two_variant_run(tmp_path: Path) -> None:
    flow = Flow(
        name="ask",
        variants=[Variant("cats", {"q": "cats"}), Variant("dogs", {"q": "dogs"})],
        steps=[
            Step("goto", {"value": "/"}),
            Step("fill", {"selector": "#q", "value": "${q}"}),
            Step("click", {"value": "#ask"}),
            Step("wait_for", {"value": "#answer:not(:empty)"}),
            Step("capture", {"name": "answer", "selector": "#answer"}),
        ],
    )
    with running_app("good") as app:
        cfg = config(fallback_signal=FallbackSignal("json_field", "q", "cats"))
        cfg.local_url = cfg.live_url = app.frontend
        pairs = run_pair(cfg, flow, tmp_path)
    assert [p.live.captures for p in pairs] == [
        {"answer": "You asked: cats"}, {"answer": "You asked: dogs"}]
    assert check_same_output_for_different_inputs(pairs, cfg) == []
    assert check_same_output_for_different_inputs(pairs[:1], cfg) == []
    assert all(check_output_differs_from_local(p, cfg) == [] for p in pairs)
    # the fixture API returns {"q": ..., "answer": ...}, so "q == cats" is a real captured JSON field
    assert [len(check_fallback_signal(p, cfg)) for p in pairs] == [1, 0]
