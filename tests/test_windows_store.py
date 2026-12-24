"""The recipe of the Microsoft Store package, without building it."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType

import pytest

FILES = Path(__file__).resolve().parents[1] / "packaging" / "windows"
CORE, UAP, RESCAP = (f"{{http://schemas.microsoft.com/appx/manifest/{name}}}" for name in ("foundation/windows10", "uap/windows10", "foundation/windows10/restrictedcapabilities"))


@pytest.fixture
def recipe(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(FILES))
    for name in ("build", "build_installer", "build_msix"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import build_msix
    return build_msix


@pytest.mark.parametrize("version, package", [("0.2.0", "1.2.0.0"), ("0.10.3", "1.10.3.0"), ("1.0.0", "2.0.0.0")])
def test_the_package_version_starts_above_0_ends_in_0_and_keeps_growing(recipe: ModuleType, version: str, package: str) -> None:
    assert recipe.package_version(version) == package


def test_the_manifest_takes_the_identity_of_partner_center(recipe: ModuleType) -> None:
    root = ET.fromstring(recipe.manifest("12345Somebody.LocalHostage", "CN=ABCD-1234", "Some & Body").encode())
    identity = root.find(f"{CORE}Identity")
    assert identity is not None and identity.attrib == {"Name": "12345Somebody.LocalHostage", "Publisher": "CN=ABCD-1234", "ProcessorArchitecture": "x64", "Version": recipe.package_version(recipe.build.version())}
    assert root.findtext(f"{CORE}Properties/{CORE}PublisherDisplayName") == "Some & Body"
    assert "@" not in re.sub(r"<!--.*?-->", "", ET.tostring(root, encoding="unicode"))


def test_the_package_is_one_app_as_the_store_wants_it_and_asks_for_one_capability(recipe: ModuleType) -> None:
    root = ET.fromstring(recipe.manifest(*recipe.DEV).encode())
    apps = {app.get("Executable"): app.find(f"{UAP}VisualElements").get("DisplayName") for app in root.iter(f"{CORE}Application")}  # type: ignore[union-attr]
    assert apps == {"LocalHostage.exe": "LocalHostage"}
    capabilities = root.find(f"{CORE}Capabilities")
    assert capabilities is not None and [(c.tag, c.get("Name")) for c in capabilities] == [(f"{RESCAP}Capability", "runFullTrust")]


def test_the_test_identity_cannot_pass_for_a_real_one(recipe: ModuleType) -> None:
    script = (FILES / "store" / "install-dev.ps1").read_text(encoding="utf-8")
    assert all("Development" in part for part in recipe.DEV) and f'"{recipe.DEV[1]}"' in script


def test_a_store_package_needs_the_whole_identity(recipe: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["build_msix.py", "--name", "Some.Name"])
    with pytest.raises(SystemExit):
        recipe.main()
    assert "needs all three" in capsys.readouterr().err


def test_a_package_name_with_the_name_of_the_user_is_packed_and_a_path_of_this_pc_is_not(recipe: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(recipe.build.getpass, "getuser", lambda: "Some")
    name = "SomeBody.LocalHostage"
    (tmp_path / "AppxManifest.xml").write_text(recipe.manifest(name, "CN=ABCD-1234", "Other"), encoding="utf-8")
    (tmp_path / "resources.pri").write_bytes(f"ms-resource://{name}/".encode("utf-16-le"))
    assert recipe.build.problems(tmp_path) and recipe.build.problems(tmp_path, name) == []
    (tmp_path / "a.pyc").write_bytes(rb"C:\Users\Some\LocalHostage\a.py")
    assert len(recipe.build.problems(tmp_path, name)) == 1


def test_every_logo_of_the_manifest_is_drawn_and_the_tools_are_pinned(recipe: ModuleType) -> None:
    named = set(re.findall(r"Assets\\(\w+)\.png", (FILES / "store" / "AppxManifest.xml").read_text(encoding="utf-8")))
    assert named == set(recipe.LOGOS)
    assert recipe.SDK[0].startswith("https://api.nuget.org/") and re.fullmatch(r"[0-9a-f]{64}", recipe.SDK[1])
    assert [recipe.look(f"Square44x44Logo.{name}") for name in ("scale-100", "targetsize-16_altform-unplated", "targetsize-16_altform-lightunplated")] == ["tile", "dark", "light"]
