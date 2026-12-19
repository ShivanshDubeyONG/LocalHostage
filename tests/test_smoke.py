import subprocess
import sys
from importlib.metadata import version

import pytest

import localhostage
from localhostage import cli


def test_version_is_set() -> None:
    assert localhostage.__version__


def test_installed_metadata_matches_package_version() -> None:
    # pyproject reads the version from __init__.py, so these must agree.
    assert version("localhostage") == localhostage.__version__


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"localhostage {localhostage.__version__}"


def test_module_entry_point_prints_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "localhostage.cli", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == f"localhostage {localhostage.__version__}"
