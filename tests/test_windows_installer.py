"""The recipe of the Windows installer, without building it. packaging/windows/check_installer.py uses the built one."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

FILES = Path(__file__).resolve().parents[1] / "packaging" / "windows"
SETUP = (FILES / "LocalHostage.iss").read_text(encoding="utf-8")


@pytest.fixture
def recipe(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(FILES))
    monkeypatch.delenv("LOCALHOSTAGE_SIGN", raising=False)
    monkeypatch.delitem(sys.modules, "build_installer", raising=False)
    monkeypatch.delitem(sys.modules, "build", raising=False)
    import build_installer
    return build_installer


def section(name: str) -> str:
    return SETUP.split(f"[{name}]")[1].split("\n[")[0]


def test_it_installs_for_the_user_only_on_x64_with_a_start_menu_entry() -> None:
    assert "PrivilegesRequired=lowest" in SETUP and "ArchitecturesAllowed=x64os" in SETUP and r"DefaultDirName={localappdata}\Programs\LocalHostage" in SETUP
    assert r'Name: "{userprograms}\LocalHostage"; Filename: "{app}\LocalHostage.exe"' in section("Icons")


def test_neither_an_update_nor_the_uninstaller_deletes_runs_or_flows() -> None:
    deleted = re.findall(r'^Type: \w+; Name: "([^"]+)"', section("InstallDelete") + section("UninstallDelete"), re.M)
    assert deleted == [r"{app}\app", r"{app}\browsers", r"{app}\runtime", r"{localappdata}\LocalHostage\WebView2", r"{localappdata}\LocalHostage"]
    assert r'Type: dirifempty; Name: "{localappdata}\LocalHostage"' in SETUP
    assert "%USERPROFILE%" not in re.sub(r"^;.*$", "", SETUP, flags=re.M)


def test_setup_and_window_know_each_other_by_the_same_name_and_the_id_never_changes() -> None:
    program = (FILES / "app" / "Program.cs").read_text(encoding="utf-8")
    assert "AppMutex=LocalHostage.App\n" in SETUP and 'Name = "LocalHostage.App"' in program
    app_id = "6C1B7B0E-6B0B-4B7E-9C53-0E8F6D1C2A41"  # another one would install a second copy beside the first
    assert f"AppId={{{{{app_id}}}" in SETUP and app_id in (FILES / "check_installer.py").read_text(encoding="utf-8")


def test_the_tools_it_downloads_are_pinned_with_a_checksum(recipe: ModuleType) -> None:
    for url, digest in (recipe.INNO, recipe.WEBVIEW):
        assert url.startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", digest)


@pytest.mark.parametrize("command, ending", [("", "-setup-unsigned"), ('"C:\\Some Tools\\signtool.exe" sign $f', "-setup")])
def test_only_a_signed_setup_gets_the_name_for_publishing(recipe: ModuleType, monkeypatch: pytest.MonkeyPatch, command: str, ending: str) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(recipe, "SIGN", command)
    monkeypatch.setattr(recipe, "inno", lambda: Path("ISCC.exe"))
    monkeypatch.setattr(recipe.build, "run", lambda *c, **env: calls.append([str(part) for part in c]))
    assert recipe.make_setup().stem == f"LocalHostage-{recipe.build.version()}-windows-x64{ending}"
    signing = [part for part in calls[0] if part.startswith(("/DSign", "/Srelease"))]
    assert signing == (["/DSign", r"/Srelease=$qC:\Some Tools\signtool.exe$q sign $f"] if command else [])


def test_the_signing_command_gets_the_file_and_may_have_spaces_in_its_path(recipe: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    script = tmp_path / "my signer.py"
    script.write_text("import sys; open(sys.argv[1], 'a').write('signed')", encoding="utf-8")
    file = tmp_path / "a program.exe"
    file.write_text("", encoding="utf-8")
    monkeypatch.setattr(recipe, "SIGN", f'"{sys.executable}" "{script}" $f')
    recipe.sign(file)
    assert file.read_text(encoding="utf-8") == "signed"


def test_a_setup_that_windows_does_not_trust_is_not_left_behind(recipe: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    setup = tmp_path / "LocalHostage-setup.exe"
    setup.write_bytes(b"MZ")
    monkeypatch.setattr(recipe, "SIGN", "signtool $f")
    for name in ("add_program", "sign"):
        monkeypatch.setattr(recipe, name, lambda *a: None)
    monkeypatch.setattr(recipe, "make_setup", lambda: setup)
    monkeypatch.setattr(recipe.build, "problems", lambda folder: [])
    monkeypatch.setattr(recipe, "signature", lambda file: "UnknownError, CN=Myself, timestamped")
    with pytest.raises(SystemExit, match="not signed and timestamped"):
        recipe.main(keep_stage=True)
    assert list(tmp_path.iterdir()) == []


def test_the_window_shows_its_own_dashboard_only_and_runs_no_scripts() -> None:
    window = (FILES / "app" / "MainWindow.cs").read_text(encoding="utf-8")
    assert "IsScriptEnabled = false" in window and "AreHostObjectsAllowed = core.Settings.IsWebMessageEnabled = core.Settings.AreDevToolsEnabled = false" in window
    assert "if (IsOwn(e.Uri)) return;" in window and "address.StartsWith(dashboard, StringComparison.Ordinal)" in window


def test_the_window_is_sharp_on_a_scaled_display() -> None:
    program, config = ((FILES / "app" / name).read_text(encoding="utf-8") for name in ("Program.cs", "LocalHostage.exe.config"))
    target = re.search(r'TargetFramework\("(.+?)"\)', program)
    assert target and f'sku="{target[1]}"' in config and 'key="DpiAwareness" value="PerMonitorV2"' in config


def test_the_window_opens_save_a_flow_itself_when_its_link_is_clicked() -> None:
    from localhostage.packaged import IN_WINDOW, SAVE_FLOW_LINK
    window, backend = ((FILES / "app" / name).read_text(encoding="utf-8") for name in ("MainWindow.cs", "Backend.cs"))
    assert f'dashboard + "{SAVE_FLOW_LINK[1:]}"' in window and '"LocalHostage-save-flow.exe"' in window
    assert f'if (inWindow) start.EnvironmentVariables["LOCALHOSTAGE_PACKAGE"] = "{IN_WINDOW}";' in backend


def test_the_start_text_is_drawn_before_the_slow_part_begins() -> None:
    window = (FILES / "app" / "MainWindow.cs").read_text(encoding="utf-8")
    begin = window[window.index("async void Begin("):window.index("void Later(")]
    assert begin.index("Starting LocalHostage") < begin.index("Refresh();") < min(begin.index(slow) for slow in ("HasRuntime()", "new Backend()", "OpenView()"))
