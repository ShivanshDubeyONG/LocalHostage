from urllib.parse import urlsplit

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.models import Confidence, Severity
from localhostage.scan_checks import host_matches, scan_to_findings
from localhostage.bundle_refs import ENDPOINT, MENTION, UNCLEAR, LocalRef
from localhostage.scanner import BundleFile, ScanResult, scan

BUNDLE = "https://shop.example.com/app.js"


def make_scan(urls: list[str], local_hosts: list[str] | None = None, use: str = ENDPOINT) -> ScanResult:
    refs = [LocalRef(file=BUNDLE, host=h, snippet=f"fetch('http://{h}:3000/api')", use=use) for h in local_hosts or []]
    return ScanResult(
        page_url="https://shop.example.com/",
        bundles=[BundleFile(url=BUNDLE, size=100)],
        local_refs=refs,
        urls=urls,
    )


def ids(findings) -> list[str]:
    return [f.check_id for f in findings]


def test_localhost_fires_when_remote() -> None:
    s = make_scan(["http://localhost:3000/api"], ["localhost"])
    (f,) = scan_to_findings(s, live_is_remote=True, expected_api_host=None)
    assert f.check_id == "localhost_in_bundle"
    assert f.severity == Severity.HIGH
    assert f.evidence[0].kind == "bundle"
    assert f.evidence[0].ref == BUNDLE
    assert "localhost:3000" in f.evidence[0].detail


def test_localhost_does_not_fire_when_live_is_local() -> None:
    s = make_scan(["http://localhost:3000/api"], ["localhost"])
    assert scan_to_findings(s, live_is_remote=False, expected_api_host=None) == []


def test_localhost_does_not_fire_without_refs() -> None:
    s = make_scan(["https://api.example.com/x"])
    assert scan_to_findings(s, live_is_remote=True, expected_api_host=None) == []


def test_localhost_evidence_is_capped() -> None:
    s = make_scan([], ["localhost"] * 9)
    (f,) = scan_to_findings(s, True, None)
    assert len(f.evidence) == 5
    assert "9 localhost URLs in 1 script" in f.summary and "showing the first 5" in f.summary


def test_a_word_or_a_guard_is_no_finding() -> None:
    assert scan_to_findings(make_scan([], ["localhost", "127.0.0.1"], MENTION), True, None) == []


def test_an_unclear_url_is_a_low_finding_that_leaves_the_cause_open() -> None:
    (f,) = scan_to_findings(make_scan(["http://localhost:3000/api"], ["localhost"], UNCLEAR), True, None)
    assert (f.check_id, f.severity, f.confidence) == ("localhost_in_bundle", Severity.LOW, Confidence.LOW)
    said = f"{f.title} {f.summary} {f.suggested_fix}"
    assert "unclear" in f.title and "does not show whether it is ever requested" in f.summary
    assert "environment variable" not in said and "redeploy" not in said


def test_one_endpoint_is_enough_and_only_endpoints_are_quoted_then() -> None:
    s = make_scan([], ["localhost"], UNCLEAR)
    s.local_refs.append(LocalRef(BUNDLE, "127.0.0.1", "fetch('http://127.0.0.1:8000/x')", ENDPOINT))
    (f,) = scan_to_findings(s, True, None)
    assert f.severity == Severity.HIGH and [e.detail for e in f.evidence] == ["fetch('http://127.0.0.1:8000/x')"]
    assert f.summary.startswith("Static scan: 1 localhost URL in 1 script")


def test_fix_text_mentions_env_var_and_rebuild() -> None:
    s = make_scan(["http://localhost:3000/api"], ["localhost"])
    findings = scan_to_findings(s, True, "api.example.com")
    assert ids(findings) == ["localhost_in_bundle", "unexpected_api_host"]
    for f in findings:
        assert "environment variable" in f.suggested_fix
        assert "rebuild" in f.suggested_fix
        assert f.evidence


def test_unexpected_host_fires_and_lists_hosts() -> None:
    s = make_scan(["https://old-api.example.com/v1", "https://cdn.example.com/lib.js"])
    (f,) = scan_to_findings(s, live_is_remote=True, expected_api_host="api-v2.example.com")
    assert f.check_id == "unexpected_api_host"
    detail = f.evidence[0].detail
    assert "old-api.example.com" in detail and "cdn.example.com" in detail
    assert "api-v2.example.com" in detail


def test_unexpected_host_does_not_fire_when_present() -> None:
    s = make_scan(["https://cdn.example.com/lib.js", "https://api-v2.example.com/v1"])
    assert scan_to_findings(s, True, "api-v2.example.com") == []


def test_unexpected_host_unset_never_fires() -> None:
    s = make_scan(["https://old-api.example.com/v1"])
    assert scan_to_findings(s, True, None) == []
    assert scan_to_findings(s, True, "") == []


def test_unexpected_host_no_absolute_urls_does_not_fire() -> None:
    s = make_scan([])
    assert scan_to_findings(s, True, "api-v2.example.com") == []


def test_unexpected_host_fires_when_live_is_local_too() -> None:
    s = make_scan(["https://old-api.example.com/v1"])
    assert ids(scan_to_findings(s, False, "api-v2.example.com")) == ["unexpected_api_host"]


@pytest.mark.parametrize(
    "url, expected, ok",
    [
        ("https://api.example.com/x", "api.example.com", True),
        ("https://api.example.com:8443/x", "api.example.com", True),  # no port given: port ignored
        ("https://API.Example.com/x", "api.example.com", True),
        ("https://api.example.com:8443/x", "api.example.com:8443", True),
        ("https://api.example.com/x", "api.example.com:8443", False),  # port given: must match
        ("https://api.example.com:9000/x", "api.example.com:8443", False),
        ("https://api.example.com.evil.com/x", "api.example.com", False),
        ("https://other.example.com/x", "api.example.com", False),
        ("http://[bad/x", "api.example.com", False),
        ("https://api.example.com:99999999/x", "api.example.com", False),
    ],
)
def test_host_matches(url: str, expected: str, ok: bool) -> None:
    assert host_matches(url, expected) is ok


def test_port_in_expected_host_through_findings() -> None:
    s = make_scan(["https://api.example.com:8443/x"])
    assert scan_to_findings(s, True, "api.example.com:8443") == []
    assert ids(scan_to_findings(s, True, "api.example.com:9000")) == ["unexpected_api_host"]


def test_real_scan_good_fixture() -> None:
    with running_app("good") as app:
        result = scan(app.frontend + "/")
        api_host = urlsplit(app.api).netloc
        # good app bakes a 127.0.0.1 URL: fine locally, a finding when live is remote
        assert scan_to_findings(result, False, api_host) == []
        assert ids(scan_to_findings(result, True, api_host)) == ["localhost_in_bundle"]
        assert ids(scan_to_findings(result, False, "api.example.com")) == ["unexpected_api_host"]


def test_real_scan_baked_fixture() -> None:
    with running_app("baked") as app:
        result = scan(app.frontend + "/")
    findings = scan_to_findings(result, True, "api.example.com")
    assert ids(findings) == ["localhost_in_bundle", "unexpected_api_host"]
    assert "http://localhost:3000/api" in findings[0].evidence[0].detail
    hosts = findings[1].evidence[0].detail
    assert "localhost:3000" in hosts and "cdn.example.com" in hosts
