import json

from localhostage.models import (
    Confidence,
    Evidence,
    Finding,
    Severity,
    severity_rank,
    sort_findings,
)


def make(check_id: str, severity: Severity) -> Finding:
    return Finding(check_id, "t", severity, Confidence.HIGH, "s")


def test_enums_are_strings():
    assert Severity.HIGH == "high"
    assert Confidence.LOW == "low"
    assert Severity("info") is Severity.INFO


def test_evidence_construction_and_defaults():
    e = Evidence(kind="request", detail="GET /api 404")
    assert e.side == "live"
    assert e.ref == ""


def test_finding_construction_and_defaults():
    f = make("x", Severity.LOW)
    assert f.evidence == []
    assert f.suggested_fix == ""


def test_default_evidence_lists_are_not_shared():
    a = make("a", Severity.LOW)
    b = make("b", Severity.LOW)
    a.evidence.append(Evidence("console", "boom"))
    assert b.evidence == []


def test_evidence_to_dict():
    e = Evidence("bundle", "found localhost", side="live", ref="app.js")
    assert e.to_dict() == {
        "kind": "bundle",
        "detail": "found localhost",
        "side": "live",
        "ref": "app.js",
    }


def test_finding_to_dict_nested_and_plain():
    f = Finding(
        "localhost_in_bundle",
        "Bundle points at localhost",
        Severity.HIGH,
        Confidence.MEDIUM,
        "summary",
        [Evidence("bundle", "snippet", ref="app.js")],
        "use an env var",
    )
    d = f.to_dict()
    assert d["severity"] == "high"
    assert type(d["severity"]) is str
    assert type(d["confidence"]) is str
    assert d["evidence"] == [
        {"kind": "bundle", "detail": "snippet", "side": "live", "ref": "app.js"}
    ]
    assert d["suggested_fix"] == "use an env var"
    assert json.loads(json.dumps(d)) == d


def test_severity_rank_order():
    ranks = [severity_rank(s) for s in (Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO)]
    assert ranks == sorted(ranks)
    assert len(set(ranks)) == 4


def test_sort_high_before_low():
    findings = [
        make("c", Severity.INFO),
        make("b", Severity.LOW),
        make("a", Severity.HIGH),
        make("d", Severity.MEDIUM),
    ]
    result = [f.severity for f in sort_findings(findings)]
    assert result == [Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]


def test_sort_ties_by_check_id_and_does_not_mutate():
    findings = [make("z", Severity.HIGH), make("a", Severity.HIGH)]
    assert [f.check_id for f in sort_findings(findings)] == ["a", "z"]
    assert [f.check_id for f in findings] == ["z", "a"]
