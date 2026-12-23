"""The wheel smoke test looks for certain files and markup, and it only runs on GitHub. This holds its lists against
the current pages, so a renamed class or a new template is noticed here first."""
from __future__ import annotations

import runpy
from pathlib import Path
from typing import Any

import pytest

from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)
from tests.test_dashboard_views import write_run

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "localhostage"
RETEST = {"compared_to": "20260101-100000", "diff": {"fixed": [], "new": [], "still present": []}}


@pytest.fixture(scope="module")
def smoke() -> dict[str, Any]:
    return runpy.run_path(str(ROOT / ".github" / "scripts" / "smoke_installed.py"))


def test_the_asset_list_names_every_template_and_stylesheet_and_nothing_that_is_gone(smoke: dict[str, Any]) -> None:
    shipped = {p.relative_to(PACKAGE).as_posix() for pattern in ("templates/**/*.j2", "static/*.css") for p in PACKAGE.glob(pattern)}
    assert shipped - set(smoke["ASSETS"]) == set()
    assert [a for a in smoke["ASSETS"] if not (PACKAGE / a).is_file()] == []


def test_the_current_pages_have_what_the_smoke_test_looks_for(smoke: dict[str, Any], dash: Dash, tmp_path: Path) -> None:  # noqa: F811
    write_run(tmp_path / "runs", "20260102-100000", retest=RETEST)
    smoke["check_page"]("New check", dash.get("/").text, smoke["HOME_HAS"])
    for tab, expected in smoke["RUN_HAS"].items():
        smoke["check_page"](tab, dash.get(f"/runs/20260102-100000/{tab}").text, expected)


@pytest.mark.parametrize("html", ["<p>nothing here</p>", '<table class="compare"></table><script></script>'])
def test_the_page_check_stops_on_missing_markup_and_on_a_script(smoke: dict[str, Any], html: str) -> None:
    with pytest.raises(SystemExit):
        smoke["check_page"]("overview", html, ['class="compare"'])
