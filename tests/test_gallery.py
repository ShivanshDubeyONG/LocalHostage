"""Each broken fixture app, run as the live side against `good` as localhost, must trigger its check."""
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from fixtures.harness import running_app
from localhostage.checks import run_checks
from localhostage.config import Config
from localhostage.flow import load_flow
from localhostage.models import Finding, Severity
from localhostage.pair import run_pair
from localhostage.scanner import scan

FLOW = Path(__file__).parent.parent / "flows" / "example.flow.yaml"

# app name -> check_id it must produce
BROKEN = {
    "wrong_host": "wrong_api_host",
    "localhost_baked": "localhost_in_bundle",
    "same_answer": "same_output_for_different_inputs",
    "cors_missing": "cors_blocked",
    "http_500": "http_error_status",
    "undefined_url": "undefined_in_url",
}


def findings_for(live_app: str, work_dir: Path) -> list[Finding]:
    with running_app("good") as local, running_app(live_app) as live:
        config = Config(
            local_url=local.frontend,
            live_url=live.frontend,
            flow=str(FLOW),
            # the API of the live app is the host the team expects to be called
            expected_api_host=urlsplit(live.api).netloc,
            # localhost_baked is about a "deployed" site, but it runs on loopback here
            live_is_remote=live_app == "localhost_baked",
        )
        pairs = run_pair(config, load_flow(FLOW), work_dir)
        return run_checks(pairs, scan(live.frontend + "/"), config)


@pytest.fixture(scope="module")
def gallery(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[Finding]]:
    return {
        name: findings_for(name, tmp_path_factory.mktemp(name))
        for name in ["good", *BROKEN]
    }


@pytest.mark.browser
@pytest.mark.parametrize("app,check_id", BROKEN.items())
def test_broken_app_produces_its_check(gallery: dict[str, list[Finding]], app: str, check_id: str) -> None:
    ids = [f.check_id for f in gallery[app]]
    assert check_id in ids, f"{app}: expected {check_id}, got {ids}"
    assert "check_crashed" not in ids


@pytest.mark.browser
def test_good_app_has_no_medium_or_high_finding(gallery: dict[str, list[Finding]]) -> None:
    serious = [f.check_id for f in gallery["good"] if f.severity in (Severity.HIGH, Severity.MEDIUM)]
    assert serious == []


@pytest.mark.browser
def test_gallery_summary(gallery: dict[str, list[Finding]]) -> None:
    detected = [app for app, check_id in BROKEN.items() if check_id in [f.check_id for f in gallery[app]]]
    print(f"\ngallery: detected {len(detected)} of {len(BROKEN)}")
    missed = sorted(set(BROKEN) - set(detected))
    assert not missed, f"not detected: {missed}"
