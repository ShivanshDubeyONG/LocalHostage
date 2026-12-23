"""The recipe of the Windows package, without building it: what is pinned, and what may not be packed."""
from __future__ import annotations

import re
import runpy
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "packaging" / "windows"


@pytest.fixture
def build(tmp_path: Path) -> dict[str, Any]:
    """build.py with a stage of its own."""
    recipe = runpy.run_path(str(FILES / "build.py"))
    recipe["problems"].__globals__["STAGE"] = tmp_path / "LocalHostage"
    (tmp_path / "LocalHostage" / "app").mkdir(parents=True)
    return recipe


def test_every_package_is_pinned_with_a_checksum_and_every_dependency_is_there() -> None:
    lines = [l for l in (FILES / "requirements.txt").read_text(encoding="utf-8").splitlines() if not l.startswith("#")]
    pinned = [re.fullmatch(r"([\w-]+)==[\w.]+ --hash=sha256:[0-9a-f]{64}", line) for line in lines]
    assert all(pinned)
    names = {m[1].lower() for m in pinned if m}
    needed = {re.split(r"[^\w-]", r)[0].lower() for r in metadata.requires("localhostage") or [] if "extra ==" not in r}
    assert needed <= names


def test_a_clean_stage_with_the_authors_name_has_no_problems(build: dict[str, Any], tmp_path: Path) -> None:
    (tmp_path / "LocalHostage" / "LICENSE.txt").write_text("Copyright (c) 2026 Shivansh Dubey", encoding="utf-8")
    assert build["problems"]() == []


@pytest.mark.parametrize("name, data", [("app/a.txt", str(ROOT).encode()), ("app/a.pyc", str(ROOT).encode("utf-16-le")), ("run.json", b"{}"), ("app/debug.log", b""), ("app/" + "long" * 9, b"")])
def test_this_machine_run_data_and_overlong_paths_are_not_packed(build: dict[str, Any], tmp_path: Path, name: str, data: bytes) -> None:
    build["problems"].__globals__["LONGEST"] = 40
    (tmp_path / "LocalHostage" / name).write_bytes(data)
    assert build["problems"]()


def test_the_launcher_and_the_readme_take_the_version_from_the_package(build: dict[str, Any]) -> None:
    from localhostage import __version__
    assert build["version"]() == __version__
    for file in ("LocalHostage.cs", "README.txt"):
        assert "@VERSION@" in (FILES / file).read_text(encoding="utf-8")
