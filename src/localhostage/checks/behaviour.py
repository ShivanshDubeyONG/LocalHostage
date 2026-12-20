from __future__ import annotations

import json
from typing import Any

from localhostage.capture import RequestRecord
from localhostage.compare import mask_text
from localhostage.config import Config, FallbackSignal
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run

MAX_EVIDENCE = 5
MAX_TEXT = 200


def _masked_outputs(run: Run, config: Config) -> dict[str, str]:
    return {name: mask_text(text, config.masks) for name, text in run.captures.items()}


def _short(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "..."


def _output_text(outputs: dict[str, str]) -> str:
    return "; ".join(f"{k}={_short(v)!r}" for k, v in sorted(outputs.items()))


def _usable(pair: RunPair) -> bool:
    # a run with a failed step has partial captures; that is a different problem
    return pair.local.ok and pair.live.ok and bool(pair.local.captures) and bool(pair.live.captures)


def check_same_output_for_different_inputs(pairs: list[RunPair], config: Config) -> list[Finding]:
    """Takes every variant's pair, because it compares across variants.

    With fewer than two usable variants there is nothing to compare, so it returns [].
    """
    usable = [p for p in pairs if _usable(p)]
    if len(usable) < 2:
        return []
    live = {tuple(sorted(_masked_outputs(p.live, config).items())) for p in usable}
    local = {tuple(sorted(_masked_outputs(p.local, config).items())) for p in usable}
    if len(live) != 1 or len(local) < 2:
        return []
    evidence: list[Evidence] = []
    for p in usable:
        evidence.append(Evidence("output", f"variant {p.variant}: {_output_text(_masked_outputs(p.live, config))}", "live"))
        evidence.append(Evidence("output", f"variant {p.variant}: {_output_text(_masked_outputs(p.local, config))}", "local"))
    return [Finding(
        check_id="same_output_for_different_inputs",
        title="Live gives the same output for different inputs",
        severity=Severity.HIGH,
        confidence=Confidence.MEDIUM,
        summary=f"{len(usable)} variants gave identical output on live, but localhost gave {len(local)} different outputs.",
        evidence=evidence[:MAX_EVIDENCE * 2],
        suggested_fix="Check that the live app reaches the real backend and is not returning a canned or cached answer. "
        "The cause could be a wrong API URL, old backend code or a fallback mode.",
    )]


def _json_field_value(req: RequestRecord, field_name: str) -> str | None:
    if not req.body_preview or req.body_truncated:
        return None  # a cut-off body is not valid JSON
    try:
        data: Any = json.loads(req.body_preview)
    except ValueError:
        return None
    if not isinstance(data, dict) or field_name not in data:
        return None
    value = data[field_name]
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)


def _signal_value(req: RequestRecord, signal: FallbackSignal) -> str | None:
    if signal.kind == "header":
        return req.headers.get(signal.name.lower())
    return _json_field_value(req, signal.name)


def check_fallback_signal(pair: RunPair, config: Config) -> list[Finding]:
    signal = config.fallback_signal
    if signal is None:
        return []
    hits = [r for r in pair.live.requests if _signal_value(r, signal) == signal.value]
    if not hits:
        return []
    what = f"header {signal.name}" if signal.kind == "header" else f"JSON field {signal.name}"
    return [Finding(
        check_id="fallback_signal",
        title="Live app reports that it is in fallback mode",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"{what} is {signal.value!r} on live ({len(hits)} response(s)), the value you configured as the fallback signal.",
        evidence=[Evidence("request", f"{r.method} {r.url} -> {what} = {signal.value!r}", "live", r.url)
                  for r in hits[:MAX_EVIDENCE]],
        suggested_fix="Find out why the live app falls back: a missing API key, an unreachable service or a failing dependency.",
    )]


def check_output_differs_from_local(pair: RunPair, config: Config) -> list[Finding]:
    # a side that stopped early may have captured an error page, not a result
    if not pair.local.ok or not pair.live.ok:
        return []
    local = _masked_outputs(pair.local, config)
    live = _masked_outputs(pair.live, config)
    # a name missing on one side means a step failed; the runner already reports that
    names = sorted(n for n in local if n in live and local[n] != live[n])
    if not names:
        return []
    evidence: list[Evidence] = []
    for n in names:
        evidence.append(Evidence("output", f"{n}: {_short(local[n])!r}", "local"))
        evidence.append(Evidence("output", f"{n}: {_short(live[n])!r}", "live"))
    return [Finding(
        check_id="output_differs_from_local",
        title="Captured output differs from localhost",
        severity=Severity.INFO,
        confidence=Confidence.LOW,
        summary=f"Variant {pair.variant}: {', '.join(names)} differs between localhost and live after masks. "
        "This is informational: some output is expected to change (data, wording).",
        evidence=evidence[:MAX_EVIDENCE * 2],
        suggested_fix="Compare the two outputs. If the difference is expected, add a regex to `masks` in the config.",
    )]


PER_PAIR_BEHAVIOUR_CHECKS = [check_fallback_signal, check_output_differs_from_local]
ACROSS_VARIANTS_CHECKS = [check_same_output_for_different_inputs]
