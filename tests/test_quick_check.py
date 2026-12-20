"""Quick Check flag rules: which target is used, what is refused, and that no file is written."""
from __future__ import annotations

from pathlib import Path

import pytest

from localhostage import cli
from localhostage.config import ConfigError
from localhostage.quick_check import check_path, check_target, quick_config, quick_flow


def run(*args: str) -> int:
    return cli.main(["check", *args])


@pytest.mark.parametrize("args, message", [
    (["--config", "x.yaml", "--local", "http://localhost:1", "--live", "https://a.example"], "not both"),
    (["--config", "x.yaml", "--live", "https://a.example"], "not both"),
    (["--path", "/search"], "--path only works with --local and --live"),
    (["--local", "http://localhost:1"], "needs both --local and --live"),
    (["--live", "https://a.example"], "needs both --local and --live"),
    (["--local", "localhost:5173", "--live", "https://a.example"], "--local must be a full URL"),
    (["--local", "http://localhost:1", "--live", "https://a.example/search"], "put the route in --path"),
    (["--local", "http://localhost:1", "--live", "https://a.example", "--path", "search"], "single /"),
    (["--local", "http://localhost:1", "--live", "http://localhost:1/"], "the same URL"),
])
def test_bad_flag_combinations_exit_2_before_anything_runs(
    args: list[str], message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(*args, "--out", str(tmp_path / "runs")) == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and message in err
    assert not (tmp_path / "runs").exists()
    assert list(tmp_path.iterdir()) == []  # no config, flow or run folder written


def test_check_without_flags_still_reads_the_default_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run() == 2
    assert "Cannot read config file localhostage.yaml" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["//evil.example/x", "/a b", "", "http://a/x"])
def test_check_path_rejects_non_routes(path: str) -> None:
    with pytest.raises(ConfigError):
        check_path(path)


def test_check_path_explains_git_bash_path_conversion() -> None:
    with pytest.raises(ConfigError, match="MSYS_NO_PATHCONV=1"):
        check_path("C:/Program Files/Git/search")


def test_check_path_keeps_query_strings() -> None:
    assert check_path("/search?q=rice") == "/search?q=rice"


def test_check_target_strips_the_trailing_slash() -> None:
    assert check_target("--live", "https://a.example/") == "https://a.example"


def test_quick_config_and_flow() -> None:
    cfg = quick_config("http://localhost:5173", "https://a.example", "/search")
    assert cfg.flow == "quick check: /search"
    assert cfg.live_is_remote is True
    assert quick_config("http://localhost:5173", "http://127.0.0.1:8000", "/").live_is_remote is False
    flow = quick_flow("/search")
    assert [(s.kind, s.args) for s in flow.steps] == [("goto", {"value": "/search"})]
    assert [v.name for v in flow.variants] == ["default"]
