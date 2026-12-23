"""What the Windows package starts: a free port, the right page, plain errors. The package itself is tested by packaging/windows/check.py."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import httpx
import pytest

from localhostage import desktop, packaged
from localhostage.dashboard.server import DashboardServer
from localhostage.serve import make_server
from tests.test_index import make_run


class OtherApp(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<h1>Another app</h1>")


@pytest.fixture(params=["127.0.0.1", ""], ids=["loopback", "every address"])
def other(request: pytest.FixtureRequest) -> Iterator[int]:
    """The port of an unrelated web app."""
    server = ThreadingHTTPServer((request.param, 0), OtherApp)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A user folder with a space, and a stand-in for the browser check. The dashboard is stopped as soon as it is opened."""
    data = tmp_path / "Some User" / "LocalHostage"
    monkeypatch.setattr(desktop, "data_dir", lambda: data)
    monkeypatch.setattr(desktop, "browser_problem", lambda: "")
    monkeypatch.chdir(tmp_path)
    return data


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []
    servers: list[DashboardServer] = []
    real = desktop.free_server

    def remember(runs: Path, flows: Path) -> DashboardServer:
        servers.append(real(runs, flows))
        return servers[-1]

    def open_and_stop(url: str) -> bool:
        urls.append(url)
        for server in servers:
            server.shutdown()
        return True

    monkeypatch.setattr(desktop, "free_server", remember)
    monkeypatch.setattr(desktop.webbrowser, "open", open_and_stop)
    return urls


def test_two_dashboards_never_share_a_port(tmp_path: Path) -> None:
    first = make_server(tmp_path, 0)
    try:
        with pytest.raises(OSError):
            make_server(tmp_path, first.server_port)
    finally:
        first.server_close()


def test_a_port_with_another_app_is_passed_over(tmp_path: Path, other: int) -> None:
    server = desktop.free_server(tmp_path, tmp_path, first=other)
    try:
        assert server.server_port != other and server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_it_opens_its_own_page_once_that_answers_and_keeps_its_data_in_the_users_folder(home: Path, opened: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert desktop.main([]) == 0
    out = capsys.readouterr().out
    assert len(opened) == 1 and opened[0] in out
    assert str(home / "runs") in out and "Close it to stop" in out
    assert (home / "runs").is_dir() and not (home / desktop.RUNNING_FILE).exists()


def test_a_second_start_opens_the_dashboard_that_is_running(home: Path, opened: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    server = make_server(home / "runs", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    home.mkdir(parents=True)
    (home / desktop.RUNNING_FILE).write_text(json.dumps({"port": server.server_port, "token": server.token}), encoding="utf-8")
    try:
        assert desktop.main([]) == 0
        assert opened == [f"http://127.0.0.1:{server.server_port}/"] and "already running" in capsys.readouterr().out
        assert desktop.main([str(home)]) == 1  # another folder needs a new start
        assert "Close its window first" in capsys.readouterr().err and len(opened) == 1
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("saved", ["", "not json", "[]", '{"port": "x"}', '{"port": 1, "token": "gone"}', '{"port": 1, "token": ""}'])
def test_a_note_left_by_a_closed_dashboard_is_ignored(tmp_path: Path, saved: str) -> None:
    (tmp_path / desktop.RUNNING_FILE).write_text(saved, encoding="utf-8")
    assert desktop.already_open(tmp_path) == ""


def test_an_unrelated_page_on_the_remembered_port_is_never_taken_for_the_dashboard(tmp_path: Path, other: int) -> None:
    for token in ("old-token", ""):
        (tmp_path / desktop.RUNNING_FILE).write_text(json.dumps({"port": other, "token": token}), encoding="utf-8")
        assert desktop.already_open(tmp_path) == ""


def test_a_browser_that_does_not_start_is_said_before_anything_opens(home: Path, opened: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(desktop, "browser_problem", lambda: "Executable doesn't exist")
    monkeypatch.setenv(packaged.PACKAGE_ENV, "1")
    assert desktop.main([]) == 1
    err = capsys.readouterr().err
    assert "did not start: Executable doesn't exist" in err and "Extract the ZIP again" in err and opened == []


def test_a_missing_driver_is_a_message_and_not_a_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing() -> None:
        raise FileNotFoundError(2, "The system cannot find the file specified")

    monkeypatch.setattr(desktop, "sync_playwright", missing)
    assert "cannot find the file" in desktop.browser_problem()


def test_folders_it_cannot_use_are_named(home: Path, opened: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert desktop.main([str(tmp_path / "nowhere")]) == 1
    assert "There is no folder" in capsys.readouterr().err
    home.parent.mkdir(parents=True)
    home.write_text("a file where the folder should be", encoding="utf-8")
    assert desktop.main([]) == 1
    assert f"Cannot write to {home}" in capsys.readouterr().err and opened == []


def test_a_project_folder_gives_the_saved_flows_and_the_runs_stay_in_the_users_folder(home: Path, opened: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Path, Path]] = []
    real = desktop.free_server
    monkeypatch.setattr(desktop, "free_server", lambda runs, flows: seen.append((runs, flows)) or real(runs, flows))
    project = tmp_path / "my project"
    project.mkdir()
    assert desktop.main([str(project)]) == 0
    assert seen == [(home / "runs", project.resolve())] and list(project.iterdir()) == []


@pytest.mark.parametrize("value, said", [("1", "Extract the ZIP again"), ("", "playwright install chromium")])
def test_the_help_for_a_broken_browser_fits_how_it_was_installed(monkeypatch: pytest.MonkeyPatch, value: str, said: str) -> None:
    monkeypatch.setenv(packaged.PACKAGE_ENV, value)
    assert said in packaged.browser_help()


def test_history_says_where_runs_are_kept(tmp_path: Path) -> None:
    make_run(tmp_path / "runs", "20260101-100000", [])
    server = make_server(tmp_path / "runs", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert str((tmp_path / "runs").resolve()) in httpx.get(f"http://127.0.0.1:{server.server_port}/history").text
    finally:
        server.shutdown()
        server.server_close()
