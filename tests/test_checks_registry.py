import pytest

import localhostage.checks as registry
from localhostage.checks import run_checks
from localhostage.config import Config
from localhostage.models import Confidence, Evidence, Finding, Severity
from localhostage.pair import RunPair
from localhostage.runner import Run
from localhostage.scanner import ScanResult


def finding(check_id: str, sev: Severity, conf: Confidence, summary: str = "s", evidence=None) -> Finding:
    return Finding(check_id, "t", sev, conf, summary, evidence or [])


def config() -> Config:
    return Config(local_url="http://localhost:3000", live_url="https://app.example.com", flow="f.yaml")


def pair(variant: str = "a") -> RunPair:
    return RunPair(variant, Run(url="http://x", variant=variant), Run(url="https://x", variant=variant))


@pytest.fixture
def isolated(monkeypatch):
    """Registry with no real checks, so tests control exactly what runs."""
    monkeypatch.setattr(registry, "PER_PAIR_CHECKS", [])
    monkeypatch.setattr(registry, "ACROSS_VARIANTS_CHECKS", [])
    monkeypatch.setattr(registry, "scan_to_findings", lambda scan, remote, host: [])
    return monkeypatch


def test_empty_pairs_and_no_scan_gives_nothing():
    assert run_checks([], None, config()) == []


def test_ordering_severity_then_confidence(isolated):
    fs = [
        finding("low_hi", Severity.LOW, Confidence.HIGH),
        finding("high_lo", Severity.HIGH, Confidence.LOW),
        finding("info_hi", Severity.INFO, Confidence.HIGH),
        finding("high_hi", Severity.HIGH, Confidence.HIGH),
        finding("med_mid", Severity.MEDIUM, Confidence.MEDIUM),
        finding("high_mid", Severity.HIGH, Confidence.MEDIUM),
    ]
    isolated.setattr(registry, "PER_PAIR_CHECKS", [lambda p, c: fs])
    ids = [f.check_id for f in run_checks([pair()], None, config())]
    assert ids == ["high_hi", "high_mid", "high_lo", "med_mid", "low_hi", "info_hi"]


def test_per_pair_crash_becomes_finding_and_others_still_run(isolated):
    def broken_check(p, c):
        raise ValueError("boom")

    ok = finding("fine", Severity.HIGH, Confidence.HIGH)
    isolated.setattr(registry, "PER_PAIR_CHECKS", [broken_check, lambda p, c: [ok]])
    result = run_checks([pair("a"), pair("b")], None, config())
    crashed = [f for f in result if f.check_id == "check_crashed"]
    assert len(crashed) == 1  # same crash on both variants is merged
    assert crashed[0].severity == Severity.INFO
    assert "broken_check" in crashed[0].summary and "boom" in crashed[0].summary
    assert [f.check_id for f in result].count("fine") == 1


def test_across_variants_crash_becomes_finding(isolated):
    def broken_across(pairs, c):
        raise RuntimeError("bad")

    isolated.setattr(registry, "ACROSS_VARIANTS_CHECKS", [broken_across])
    result = run_checks([pair()], None, config())
    assert [f.check_id for f in result] == ["check_crashed"]
    assert "broken_across" in result[0].summary


def test_scan_crash_becomes_finding(isolated):
    def broken_scan(scan, remote, host):
        raise KeyError("x")

    isolated.setattr(registry, "scan_to_findings", broken_scan)
    result = run_checks([pair()], ScanResult(page_url="https://x"), config())
    assert [f.check_id for f in result] == ["check_crashed"]
    assert "scan_to_findings" in result[0].summary


def test_scan_none_skips_scan_check(isolated):
    calls = []
    isolated.setattr(registry, "scan_to_findings", lambda *a: calls.append(a) or [])
    assert run_checks([pair()], None, config()) == []
    assert calls == []


def test_across_check_runs_once_with_all_pairs(isolated):
    seen = []
    isolated.setattr(registry, "ACROSS_VARIANTS_CHECKS", [lambda pairs, c: seen.append(len(pairs)) or []])
    run_checks([pair("a"), pair("b"), pair("c")], None, config())
    assert seen == [3]


def test_per_pair_check_runs_once_per_pair(isolated):
    seen = []
    isolated.setattr(registry, "PER_PAIR_CHECKS", [lambda p, c: seen.append(p.variant) or []])
    run_checks([pair("a"), pair("b")], None, config())
    assert seen == ["a", "b"]


def test_duplicates_merge_and_evidence_is_capped(isolated):
    def per_variant(p, c):
        evs = [Evidence("request", f"{p.variant}{i}") for i in range(4)]
        return [finding("dup", Severity.HIGH, Confidence.HIGH, "same", evs)]

    isolated.setattr(registry, "PER_PAIR_CHECKS", [per_variant])
    result = run_checks([pair("a"), pair("b")], None, config())
    assert len(result) == 1
    assert [e.detail for e in result[0].evidence] == ["a0", "a1", "a2", "a3", "b0"]


def test_different_summaries_are_not_merged(isolated):
    isolated.setattr(
        registry, "PER_PAIR_CHECKS",
        [lambda p, c: [finding("x", Severity.INFO, Confidence.LOW, f"v {p.variant}")]],
    )
    assert len(run_checks([pair("a"), pair("b")], None, config())) == 2


def test_real_checks_on_empty_runs_do_not_crash():
    result = run_checks([pair()], None, config())
    assert all(f.check_id != "check_crashed" for f in result)
