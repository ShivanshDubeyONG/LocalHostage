from __future__ import annotations

from typing import Callable

from localhostage.config import Config
from localhostage.models import Confidence, Finding, Severity, lead_rank, severity_rank
from localhostage.pair import RunPair
from localhostage.scan_checks import scan_to_findings
from localhostage.scanner import ScanResult

from .behaviour import ACROSS_VARIANTS_CHECKS, PER_PAIR_BEHAVIOUR_CHECKS
from .network import MAX_EVIDENCE, NETWORK_CHECKS
from .page import PAGE_CHECKS

PER_PAIR_CHECKS = PAGE_CHECKS + NETWORK_CHECKS + PER_PAIR_BEHAVIOUR_CHECKS

_CONFIDENCE_ORDER = [Confidence.HIGH, Confidence.MEDIUM, Confidence.LOW]


def _crashed(name: str, exc: Exception) -> Finding:
    return Finding(
        check_id="check_crashed",
        title="A check crashed",
        severity=Severity.INFO,
        confidence=Confidence.HIGH,
        summary=f"The check '{name}' raised {type(exc).__name__}: {exc}. Its result is missing from this report.",
        suggested_fix="This is a bug in LocalHostage, not in your app. Please report it with the message above.",
    )


def _safe(name: str, call: Callable[[], list[Finding]]) -> list[Finding]:
    try:
        return call()
    except Exception as exc:  # one broken check must not hide the others
        return [_crashed(name, exc)]


def _merge(findings: list[Finding]) -> list[Finding]:
    """Same check, title and summary from several variants becomes one finding."""
    merged: dict[tuple[str, str, str], Finding] = {}
    for f in findings:
        key = (f.check_id, f.title, f.summary)
        if key not in merged:
            merged[key] = f
            continue
        seen = merged[key].evidence
        for e in f.evidence:
            if e not in seen and len(seen) < MAX_EVIDENCE:
                seen.append(e)
    return list(merged.values())


def _sort_key(f: Finding) -> tuple[int, int, int, str]:
    return (severity_rank(f.severity), lead_rank(f.check_id), _CONFIDENCE_ORDER.index(f.confidence), f.check_id)


def run_checks(pairs: list[RunPair], scan: ScanResult | None, config: Config) -> list[Finding]:
    """Run every check over all variant pairs. `scan` may be None: the bundle check is then skipped."""
    findings: list[Finding] = []
    for pair in pairs:
        for check in PER_PAIR_CHECKS:
            findings += _safe(check.__name__, lambda c=check, p=pair: c(p, config))
    for check in ACROSS_VARIANTS_CHECKS:
        findings += _safe(check.__name__, lambda c=check: c(pairs, config))
    if scan is not None:
        findings += _safe(
            "scan_to_findings",
            lambda: scan_to_findings(scan, config.live_is_remote, config.expected_api_host),
        )
    return sorted(_merge(findings), key=_sort_key)
