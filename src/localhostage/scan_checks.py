from __future__ import annotations

from urllib.parse import urlsplit

from localhostage.bundle_refs import ENDPOINT, MENTION, LocalRef
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.scanner import ScanResult

MAX_EVIDENCE = 5

FIX = (
    "Check the production environment variable that sets the API URL (for example "
    "VITE_API_URL or NEXT_PUBLIC_API_URL) in your deploy settings, then rebuild and "
    "redeploy. These values are baked into the bundle at build time, so changing the "
    "variable without rebuilding does nothing."
)


def _host_part(url: str, with_port: bool) -> str:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:  # e.g. a bad port or a bracket in a template string
        return ""
    return f"{host}:{port}" if with_port and port else host


def host_matches(url: str, expected: str) -> bool:
    """Compare by host only, unless `expected` has a port: then the port must match too."""
    expected = expected.strip().lower()
    with_port = ":" in expected
    return _host_part(url, with_port) == expected


def _found_hosts(urls: list[str]) -> list[str]:
    hosts: list[str] = []
    for url in urls:
        host = _host_part(url, with_port=True)
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def _localhost_finding(refs: list[LocalRef]) -> Finding:
    """The scripts were only read here. Whether the page used the URL is what check_localhost_request looks at."""
    sure = [r for r in refs if r.use == ENDPOINT]
    refs = sure or refs
    evidence = [Evidence(kind="bundle", detail=r.snippet, side="live", ref=r.file) for r in refs[:MAX_EVIDENCE]]
    files = len({r.file for r in refs})
    where = f"{len(refs)} localhost URL{'' if len(refs) == 1 else 's'} in {files} script{'' if files == 1 else 's'} of the deployed page"
    more = f" (showing the first {MAX_EVIDENCE})" if len(refs) > MAX_EVIDENCE else ""
    if not sure:
        return Finding(
            check_id="localhost_in_bundle",
            title="Deployed JavaScript contains a localhost URL, use unclear",
            severity=Severity.LOW,
            confidence=Confidence.LOW,
            summary=f"Static scan: {where}{more}. The code does not show whether it is ever requested; it can be a default or a local-only branch.",
            evidence=evidence,
            suggested_fix="Open the quoted line and see when that URL is used.",
        )
    return Finding(
        check_id="localhost_in_bundle",
        title="Deployed JavaScript is set up to call localhost",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"Static scan: {where} configured as an endpoint{more}. Browsers on other machines cannot reach your localhost.",
        evidence=evidence,
        suggested_fix=FIX,
    )


def _api_host_finding(scan: ScanResult, expected: str) -> Finding:
    hosts = _found_hosts(scan.urls)
    return Finding(
        check_id="unexpected_api_host",
        title="Expected API host not found in the bundle",
        severity=Severity.MEDIUM,
        confidence=Confidence.MEDIUM,
        summary=(
            f"The deployed bundle has absolute URLs but none use {expected}. "
            "The app may call a different API than the one you expect."
        ),
        evidence=[
            Evidence(
                kind="bundle",
                detail=f"expected {expected}; hosts found in bundle: {', '.join(hosts)}",
                side="live",
                ref=scan.bundles[0].url if len(scan.bundles) == 1 else scan.page_url,
            )
        ],
        suggested_fix=FIX,
    )


def scan_to_findings(
    scan: ScanResult, live_is_remote: bool, expected_api_host: str | None
) -> list[Finding]:
    findings: list[Finding] = []
    urls = [r for r in scan.local_refs if r.use != MENTION]
    if live_is_remote and urls:
        findings.append(_localhost_finding(urls))
    # No absolute URLs means the app may use relative paths, so there is nothing to compare.
    if expected_api_host and scan.urls:
        if not any(host_matches(u, expected_api_host) for u in scan.urls):
            findings.append(_api_host_finding(scan, expected_api_host))
    return findings
