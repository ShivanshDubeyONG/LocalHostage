"""The dashboard behind the window of the installed Windows app. The window itself is tested by packaging/windows/check_installer.py."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from localhostage import desktop, packaged, window_backend


class Window(io.StringIO):
    """Stands for the pipe from the window: read() returns when it is closed, never before."""

    def __init__(self) -> None:
        super().__init__()
        self.gone = threading.Event()

    def read(self, size: int | None = -1) -> str:
        self.gone.wait(20)
        return ""


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "Some User" / "LocalHostage"
    monkeypatch.setattr(desktop, "data_dir", lambda: data)
    monkeypatch.setattr(desktop, "browser_problem", lambda: "")
    monkeypatch.chdir(tmp_path)
    return data


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    monkeypatch.setattr(window_backend, "tell", lambda **m: messages.append(m))
    return messages


def test_it_says_when_the_dashboard_is_ready_and_stops_with_the_window(home: Path, told: list[dict[str, str]]) -> None:
    window, codes = Window(), []
    thread = threading.Thread(target=lambda: codes.append(window_backend.main([], window)))
    thread.start()
    while not told and thread.is_alive():
        thread.join(0.05)
    url = told[0]["ready"]
    assert url.startswith("http://127.0.0.1:") and b"Compare one route" in urllib.request.urlopen(url, timeout=5).read()
    window.gone.set()
    thread.join(10)
    assert codes == [0] and (home / "runs").is_dir()
    with pytest.raises(OSError):
        urllib.request.urlopen(url, timeout=2)
    assert not (home / desktop.RUNNING_FILE).exists(), "the note is only for a dashboard that opened in the browser"


def test_a_broken_browser_is_said_although_the_dashboard_is_ready(home: Path, told: list[dict[str, str]], monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window()

    def broken() -> str:
        window.gone.set()
        return "Executable doesn't exist"

    monkeypatch.setattr(desktop, "browser_problem", broken)
    monkeypatch.setenv(packaged.PACKAGE_ENV, packaged.INSTALLED)
    window_backend.main([], window)
    for thread in threading.enumerate():
        if thread.name.endswith("(_check_browser)"):
            thread.join(5)
    assert "ready" in told[0] and "Executable doesn't exist" in told[1]["browser"] and "Install LocalHostage again" in told[1]["browser"]


def test_folders_it_cannot_use_are_named(home: Path, told: list[dict[str, str]], tmp_path: Path) -> None:
    assert window_backend.main([str(tmp_path / "nowhere")], io.StringIO()) == 1
    home.parent.mkdir(parents=True)
    home.write_text("a file where the folder should be", encoding="utf-8")
    assert window_backend.main([], io.StringIO()) == 1
    assert "There is no folder" in told[0]["failed"] and f"Cannot write to {home}" in told[1]["failed"]


def test_messages_are_lines_of_json(capsys: pytest.CaptureFixture[str]) -> None:
    window_backend.tell(failed="two\nlines")
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and json.loads(out) == {"failed": "two\nlines"}


def test_the_process_ends_when_its_input_is_closed(tmp_path: Path) -> None:
    code = f"from localhostage import desktop, window_backend as w; from pathlib import Path; desktop.data_dir = lambda: Path({str(tmp_path / 'data')!r}); desktop.browser_problem = lambda: ''; w.main([])"
    process = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert process.stdin and process.stdout and "ready" in json.loads(process.stdout.readline())
    process.stdin.close()
    assert process.wait(15) == 0


@pytest.mark.parametrize("value, place", [("", ""), ("1", "in the folder LocalHostage was extracted to"), ("app", "in the Start menu")])
def test_saving_a_flow_is_explained_for_the_way_it_was_installed(monkeypatch: pytest.MonkeyPatch, value: str, place: str) -> None:
    monkeypatch.setenv(packaged.PACKAGE_ENV, value)
    assert packaged.save_flow_place().endswith(place) and packaged.is_packaged() == bool(value)
