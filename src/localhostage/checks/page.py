"""Checks on the page itself: the document status, redirects, static files and live-only errors.

A 5xx document is left to document_status.py, which also stops the flow on that side.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from localhostage.capture import RequestRecord
from localhostage.compare import mask_text, pair_requests
from localhostage.config import Config
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run, StepResult

from .network import API_TYPES, CORS_RE, MAX_EVIDENCE

# Chromium logs this for every resource that came back 4xx/5xx; the request checks cover those
RESOURCE_CONSOLE = "Failed to load resource"
ORIGIN_RE = re.compile(r"https?://[^/\s'\"]+")


def _gotos(run: Run) -> dict[int, StepResult]:
    return {s.index: s for s in run.steps if s.kind == "goto" and s.status is not None}


def _goto_evidence(variant: str, side: str, step: StepResult, detail: str) -> Evidence:
    return Evidence(
        kind="request", detail=detail, side=side, ref=step.final_url,
        variant=variant, step_index=step.index, status=step.status,
    )


def _hops(step: StepResult) -> str:
    chain = [f"{h['url']} ({h['status']})" for h in step.redirects]
    return " -> ".join(chain + [f"{step.final_url} ({step.status})"])


def check_document_status_differs(pair: RunPair, config: Config) -> list[Finding]:
    findings = []
    local_gotos = _gotos(pair.local)
    for index, live in _gotos(pair.live).items():
        local = local_gotos.get(index)
        if local is None or local.status >= 500 or live.status >= 500:
            continue
        if (live.status >= 400) == (local.status >= 400):
            continue
        bad_side = "live" if live.status >= 400 else "local"
        bad = live if bad_side == "live" else local
        findings.append(Finding(
            check_id="document_status_differs",
            title=f"The page returned HTTP {bad.status} on {bad_side} only",
            severity=Severity.HIGH if bad_side == "live" else Severity.MEDIUM,
            confidence=Confidence.HIGH,
            summary=(
                f"Variant '{pair.variant}': step {index + 1} (goto {live.args.get('value', '')}) got "
                f"HTTP {local.status} from {local.final_url} on local and HTTP {live.status} from "
                f"{live.final_url} on live."
            ),
            evidence=[
                _goto_evidence(pair.variant, "local", local, f"document returned HTTP {local.status}"),
                _goto_evidence(pair.variant, "live", live, f"document returned HTTP {live.status}"),
            ],
            suggested_fix=(
                f"Check that the route exists on {bad_side}: the router or URL config, a missing static "
                f"file, or a deploy that did not include it. The {bad_side} server log shows how it was handled."
            ),
        ))
    return findings


def check_redirect_differs(pair: RunPair, config: Config) -> list[Finding]:
    findings = []
    local_gotos = _gotos(pair.local)
    for index, live in _gotos(pair.live).items():
        local = local_gotos.get(index)
        if local is None or not (local.redirects or live.redirects):
            continue
        if urlsplit(local.final_url).path == urlsplit(live.final_url).path:
            continue
        findings.append(Finding(
            check_id="redirect_differs",
            title="The page ends at a different path on local and live",
            severity=Severity.MEDIUM,
            confidence=Confidence.HIGH,
            summary=(
                f"Variant '{pair.variant}': step {index + 1} (goto {live.args.get('value', '')}) ended at "
                f"{urlsplit(local.final_url).path} on local and {urlsplit(live.final_url).path} on live."
            ),
            evidence=[
                _goto_evidence(pair.variant, "local", local, _hops(local)),
                _goto_evidence(pair.variant, "live", live, _hops(live)),
            ],
            suggested_fix=(
                "Follow the redirect chain on live. Common causes: a login wall, a trailing-slash or "
                "HTTPS rule on the host, or a missing route that falls back to another page."
            ),
        ))
    return findings


def _static(requests: list[RequestRecord]) -> list[RequestRecord]:
    return [r for r in requests if r.resource_type not in API_TYPES and r.resource_type != "document"]


def _bad(r: RequestRecord | None) -> bool:
    return r is not None and r.status is not None and r.status >= 400


def check_resource_failed_live(pair: RunPair, config: Config) -> list[Finding]:
    pairing = pair_requests(_static(pair.local.requests), _static(pair.live.requests))
    bad = [(local, live) for local, live in pairing.pairs if _bad(live) and not _bad(local)]
    bad += [(None, live) for live in pairing.only_live if _bad(live)]
    if not bad:
        return []
    evidence = []
    for local, live in bad[:MAX_EVIDENCE]:
        evidence.append(Evidence("request", f"{live.resource_type} {live.url} -> {live.status}", "live", live.url))
        if local is not None:
            evidence.append(Evidence("request", f"{local.resource_type} {local.url} -> {local.status}", "local", local.url))
    first = bad[0][1]
    return [Finding(
        check_id="resource_failed_live",
        title="A static file fails to load on live",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"{len(bad)} script, style, image or font request(s) returned an error on live only, "
        f"for example {first.url} ({first.status}).",
        evidence=evidence[:MAX_EVIDENCE * 2],
        suggested_fix="Check that the build output was deployed and that the asset base path matches the live URL.",
    )]


def _normal(text: str, config: Config) -> str:
    return mask_text(ORIGIN_RE.sub("<origin>", text), config.masks)


def check_page_error_live(pair: RunPair, config: Config) -> list[Finding]:
    local = {_normal(e, config) for e in pair.local.page_errors}
    only_live = [e for e in pair.live.page_errors if _normal(e, config) not in local]
    if not only_live:
        return []
    return [Finding(
        check_id="page_error_live",
        title="The live page throws a JavaScript error that local does not",
        severity=Severity.MEDIUM,
        confidence=Confidence.MEDIUM,
        summary=f"Variant '{pair.variant}': {len(only_live)} uncaught error(s) on live only, first: {only_live[0][:200]}",
        evidence=[Evidence("console", e[:500], "live", pair.live.url) for e in only_live[:MAX_EVIDENCE]],
        suggested_fix="Open the live page with the browser console open. Missing env vars in the build often show up this way.",
    )]


def _plain_errors(run: Run) -> list[str]:
    return [m.text for m in run.console
            if m.type == "error" and RESOURCE_CONSOLE not in m.text and not CORS_RE.search(m.text)]


def check_console_error_live(pair: RunPair, config: Config) -> list[Finding]:
    local = {_normal(t, config) for t in _plain_errors(pair.local)}
    only_live = [t for t in _plain_errors(pair.live) if _normal(t, config) not in local]
    if not only_live:
        return []
    return [Finding(
        check_id="console_error_live",
        title="The live page logs console errors that local does not",
        severity=Severity.LOW,
        confidence=Confidence.MEDIUM,
        summary=f"Variant '{pair.variant}': {len(only_live)} console error(s) on live only, first: {only_live[0][:200]}",
        evidence=[Evidence("console", t[:500], "live", pair.live.url) for t in only_live[:MAX_EVIDENCE]],
        suggested_fix="Read the messages in the live browser console; they may explain a later difference.",
    )]


PAGE_CHECKS = [
    check_document_status_differs,
    check_redirect_differs,
    check_resource_failed_live,
    check_page_error_live,
    check_console_error_live,
]
