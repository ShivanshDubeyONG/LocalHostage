from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.compare import extract_host, pair_requests
from localhostage.config import Config, is_loopback_url
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.scan_checks import host_matches

API_TYPES = {"fetch", "xhr"}
BAD_SEGMENTS = {"undefined", "null", "[object Object]"}
MAX_EVIDENCE = 5

# Chromium wording, seen with Playwright 1.66.1 (see docs/development/PROGRESS.md, P4-T2):
# "Access to fetch at '<url>' from origin '<origin>' has been blocked by CORS policy: ..."
CORS_RE = re.compile(r"Access to \S+ at '([^']+)' from origin '[^']*' has been blocked by CORS policy")


def _api_requests(requests: list[RequestRecord]) -> list[RequestRecord]:
    return [r for r in requests if r.resource_type in API_TYPES]


def _request_evidence(req: RequestRecord, side: str = "live", detail: str = "") -> Evidence:
    if not detail:
        status = req.status if req.status is not None else "no response"
        detail = f"{req.method} {req.url} -> {status}"
    return Evidence(kind="request", detail=detail, side=side, ref=req.url)


def _cap(evidence: list[Evidence]) -> list[Evidence]:
    return evidence[:MAX_EVIDENCE]


def _cors_urls(console: list[ConsoleRecord]) -> dict[str, ConsoleRecord]:
    """Blocked request URL -> the console message that reported it."""
    found: dict[str, ConsoleRecord] = {}
    for msg in console:
        m = CORS_RE.search(msg.text) if msg.type == "error" else None
        if m:
            found.setdefault(m.group(1), msg)
    return found


def check_wrong_api_host(pair: RunPair, config: Config) -> list[Finding]:
    expected = config.expected_api_host
    if not expected:
        return []
    page_host = extract_host(pair.live.url)
    bad = []
    for req in _api_requests(pair.live.requests):
        host = extract_host(req.url)
        # same-origin calls (a proxy path like /api) are not "another API host"
        if host and host != page_host and not host_matches(req.url, expected):
            bad.append(req)
    if not bad:
        return []
    hosts = sorted({extract_host(r.url) for r in bad})
    return [Finding(
        check_id="wrong_api_host",
        title="Live app calls an unexpected API host",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"The live page called {', '.join(hosts)} but expected_api_host is {expected}.",
        evidence=_cap([_request_evidence(r) for r in bad]),
        suggested_fix="Check the API base URL setting used when the live app was built or deployed.",
    )]


def check_localhost_request(pair: RunPair, config: Config) -> list[Finding]:
    """The live page itself asked for an address on this machine. This was seen in the browser, not read in a script."""
    if not config.live_is_remote:
        return []
    own = extract_host(pair.live.url)
    named = {e.ref for f in check_wrong_api_host(pair, config) for e in f.evidence}  # already told, with the host it should be
    sent = [r for r in pair.live.requests if is_loopback_url(r.url) and extract_host(r.url) != own and r.url not in named]
    if not sent:
        return []
    hosts = ", ".join(sorted({extract_host(r.url) for r in sent}))
    return [Finding(
        check_id="live_requests_localhost",
        title="The live page sent a request to localhost",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"In the browser, the live page sent {len(sent)} request(s) to {hosts}. For every other visitor that is their own computer, "
        "so it fails there even when it is answered here.",
        evidence=_cap([_request_evidence(r) for r in sent]),
        suggested_fix="Find where the live page gets this address from, and set the address of the deployed API instead.",
    )]


def _bad_segment(url: str) -> str:
    for part in unquote(urlsplit(url).path).split("/"):
        if part in BAD_SEGMENTS:
            return part
    return ""


def check_undefined_in_url(pair: RunPair, config: Config) -> list[Finding]:
    bad = [(r, _bad_segment(r.url)) for r in pair.live.requests]
    bad = [(r, seg) for r, seg in bad if seg]
    if not bad:
        return []
    return [Finding(
        check_id="undefined_in_url",
        title="A live request URL contains a missing value",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"The path of {bad[0][0].url} has a part that is literally '{bad[0][1]}'. "
        "A variable was empty when the URL was built.",
        evidence=_cap([_request_evidence(r) for r, _ in bad]),
        suggested_fix="Find where this URL is built and check the variable (often an env var or an id) is set in production.",
    )]


def check_http_error_status(pair: RunPair, config: Config) -> list[Finding]:
    pairing = pair_requests(_api_requests(pair.local.requests), _api_requests(pair.live.requests))
    evidence: list[Evidence] = []
    for local, live in pairing.pairs:
        if live.status is None or local.status is None:
            continue  # no response yet, or no response at all: nothing to compare
        if live.status >= 400 and local.status < 400:
            evidence.append(_request_evidence(local, "local"))
            evidence.append(_request_evidence(live, "live"))
    if not evidence:
        return []
    return [Finding(
        check_id="http_error_status",
        title="A request succeeds locally but returns an error live",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"{len(evidence) // 2} API request(s) returned 4xx/5xx on live and succeeded on localhost.",
        evidence=_cap(evidence),
        suggested_fix="Open the failing request in the live server logs. Compare env vars, database and auth with local.",
    )]


def check_request_failed(pair: RunPair, config: Config) -> list[Finding]:
    cors = _cors_urls(pair.live.console)
    # cors has its own check; a request with a status got an answer (resource_failed_live covers those)
    failed = [r for r in pair.live.requests if r.failure and r.status is None and r.url not in cors]
    if not failed:
        return []
    return [Finding(
        check_id="request_failed",
        title="A live request failed at network level",
        severity=Severity.HIGH,
        confidence=Confidence.MEDIUM,
        summary=f"{len(failed)} live request(s) never got a response, for example {failed[0].url} ({failed[0].failure}).",
        evidence=_cap([_request_evidence(r, detail=f"{r.method} {r.url} failed: {r.failure}") for r in failed]),
        suggested_fix="Check the host name, that the server is running, and that its certificate is valid.",
    )]


def check_mixed_content(pair: RunPair, config: Config) -> list[Finding]:
    if urlsplit(pair.live.url).scheme != "https":
        return []
    # http://localhost is treated as secure by Chromium, so it is not mixed content
    bad = [r for r in pair.live.requests
           if urlsplit(r.url).scheme == "http" and not is_loopback_url(r.url)]
    if not bad:
        return []
    return [Finding(
        check_id="mixed_content",
        title="HTTPS page requests an http:// URL",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"The live page is https but requested {bad[0].url}. Browsers block or upgrade this.",
        evidence=_cap([_request_evidence(r) for r in bad]),
        suggested_fix="Change the URL to https:// (often the API base URL env var).",
    )]


def check_cors_blocked(pair: RunPair, config: Config) -> list[Finding]:
    cors = _cors_urls(pair.live.console)
    if not cors:
        return []
    by_url = {r.url: r for r in pair.live.requests}
    evidence: list[Evidence] = []
    for url, msg in cors.items():
        evidence.append(Evidence(kind="console", detail=msg.text, side="live", ref=url))
        if url in by_url:
            req = by_url[url]
            evidence.append(_request_evidence(req, detail=f"{req.method} {req.url} failed: {req.failure or 'no failure text'}"))
    return [Finding(
        check_id="cors_blocked",
        title="Browser blocked a live request (CORS)",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"The browser blocked {next(iter(cors))} because the API did not allow the page's origin.",
        evidence=_cap(evidence),
        suggested_fix="Add the live site's origin to the API's allowed CORS origins and redeploy the API.",
    )]


def check_slow_response(pair: RunPair, config: Config) -> list[Finding]:
    slow = [r for r in _api_requests(pair.live.requests)
            if r.duration_ms is not None and r.duration_ms > config.slow_ms]
    if not slow:
        return []
    return [Finding(
        check_id="slow_response",
        title="A live API request is slow",
        severity=Severity.LOW,
        confidence=Confidence.MEDIUM,
        summary=f"{len(slow)} live API request(s) took longer than {config.slow_ms} ms.",
        evidence=_cap([_request_evidence(r, detail=f"{r.method} {r.url} took {r.duration_ms:.0f} ms") for r in slow]),
        suggested_fix="Check for a cold start, a slow database or a far-away region.",
    )]


NETWORK_CHECKS = [
    check_wrong_api_host,
    check_localhost_request,
    check_undefined_in_url,
    check_http_error_status,
    check_request_failed,
    check_mixed_content,
    check_cors_blocked,
    check_slow_response,
]
