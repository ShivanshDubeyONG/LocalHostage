from pathlib import Path

import pytest

from localhostage import cli
from localhostage.demo_apps.harness import running_app


def write_config(tmp_path: Path, live_url: str, extra: str = "") -> str:
    path = tmp_path / "localhostage.yaml"
    path.write_text(
        f"local_url: http://localhost:5173\nlive_url: {live_url}\nflow: flow.yaml\n{extra}",
        encoding="utf-8",
    )
    return str(path)


def test_clean_scan_exits_0(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with running_app("good") as app:
        config = write_config(tmp_path, app.frontend)
        code = cli.main(["scan", "--config", config])
    assert code == 0
    assert "No findings." in capsys.readouterr().out


def test_baked_localhost_exits_1_with_finding_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with running_app("baked") as app:
        # the fixture is served from loopback, so force "remote" to act like a deployed site
        config = write_config(tmp_path, app.frontend, "live_is_remote: true\nexpected_api_host: api.example.com\n")
        code = cli.main(["scan", "--config", config])
    out = capsys.readouterr().out
    assert code == 1
    assert "localhost_in_bundle" in out
    assert "unexpected_api_host" in out
    assert "localhost:3000" in out
    assert "Fix:" in out


def test_missing_config_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["scan", "--config", str(tmp_path / "nope.yaml")])
    captured = capsys.readouterr()
    assert code == 2
    assert "Cannot read config file" in captured.err
    assert captured.out == ""


def test_invalid_config_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("local_url: http://localhost:5173\n", encoding="utf-8")
    code = cli.main(["scan", "--config", str(bad)])
    assert code == 2
    assert "live_url" in capsys.readouterr().err


def test_unreachable_url_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with running_app("good") as app:
        dead_url = app.frontend  # port is closed once the block ends
    config = write_config(tmp_path, dead_url)
    code = cli.main(["scan", "--config", config])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err.startswith("error:")


def test_version_still_works(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
