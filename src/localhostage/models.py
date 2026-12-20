from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# Position in this list is the sort rank (lower sorts first).
_SEVERITY_ORDER = [Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]


def severity_rank(severity: Severity) -> int:
    return _SEVERITY_ORDER.index(severity)


# within one severity these come first: they say most directly what broke on the page
LEAD_CHECKS = [
    "document_http_error",
    "document_status_differs",
    "redirect_differs",
    "resource_failed_live",
    "document_http_error_both",
]


def lead_rank(check_id: str) -> int:
    return LEAD_CHECKS.index(check_id) if check_id in LEAD_CHECKS else len(LEAD_CHECKS)


@dataclass
class Evidence:
    kind: str  # request / console / bundle / screenshot / output
    detail: str
    side: str = "live"  # local / live
    ref: str = ""  # url or file path
    # set only by the document HTTP checks, so retest can tell which navigation it was
    variant: str = ""
    step_index: int | None = None  # 0-based, like StepResult.index
    status: int | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "kind": self.kind,
            "detail": self.detail,
            "side": self.side,
            "ref": self.ref,
        }
        if self.variant:
            d.update(variant=self.variant, step_index=self.step_index, status=self.status)
        return d


@dataclass
class Finding:
    check_id: str
    title: str
    severity: Severity
    confidence: Confidence
    summary: str
    evidence: list[Evidence] = field(default_factory=list)
    suggested_fix: str = ""

    def to_dict(self) -> dict[str, Any]:
        # asdict would keep the enum members; .value gives plain strings.
        return {
            "check_id": self.check_id,
            "title": self.title,
            "severity": self.severity.value,
            "confidence": self.confidence.value,
            "summary": self.summary,
            "evidence": [e.to_dict() for e in self.evidence],
            "suggested_fix": self.suggested_fix,
        }

    def sort_key(self) -> tuple[int, int, str]:
        return (severity_rank(self.severity), lead_rank(self.check_id), self.check_id)


def sort_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=Finding.sort_key)
