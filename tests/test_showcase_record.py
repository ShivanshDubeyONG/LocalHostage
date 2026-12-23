"""The two runs of the showcase, recorded again from their fixture. In a file of its own because the recorder starts its own Playwright."""
from __future__ import annotations

from pathlib import Path

import pytest

from showcase import record

pytestmark = pytest.mark.browser


def test_the_recorder_makes_the_crash_and_its_retest_from_the_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record, "LOCAL_PORT", 0)
    monkeypatch.setattr(record, "TIMEOUT_S", 10.0)  # a browser that starts cold can need more than the 5 s of the recording
    crash, fixed = record.record(tmp_path / "recorded")
    assert (crash["verdict"], fixed["verdict"]) == ("fail", "pass")
    assert len(list((tmp_path / "recorded").glob("*/report.json"))) == 2
