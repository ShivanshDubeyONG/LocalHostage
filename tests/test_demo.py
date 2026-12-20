import json
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from localhostage import demo
from localhostage.cli import main
from localhostage.demo_apps import harness


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "localhostage", "demo", *args],
        capture_output=True, text=True, timeout=180,
    )


def test_unknown_name_lists_valid_names(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert main(["demo", "--broken", "nope", "--out", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "nope" in err
    for name in [*demo.BROKEN, "none"]:
        assert name in err
    assert not list(tmp_path.iterdir())


def test_every_demo_app_has_files() -> None:
    for name in ["good", *demo.BROKEN]:
        folder = harness.FRONTEND_DIRS.get(name, name)
        assert (demo.APPS_DIR / folder / "index.html").is_file(), name
    assert demo.FLOW.is_file()


def test_package_data_covers_demo_files() -> None:
    root = Path(__file__).parent.parent
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    for pattern in ("demo_apps/*.yaml", "demo_apps/*/*.html", "demo_apps/*/*.js"):
        assert pattern in text
    # the patterns are one folder deep, so no data file may sit deeper
    for path in demo.APPS_DIR.rglob("*"):
        if path.is_file() and path.suffix in {".html", ".js", ".yaml"}:
            assert len(path.relative_to(demo.APPS_DIR).parts) <= 2, path


@pytest.mark.browser
def test_demo_default_exits_1_and_writes_report(tmp_path: Path) -> None:
    proc = run_cli("--out", str(tmp_path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert len(list(tmp_path.glob("*/report.html"))) == 1
    report = json.loads(next(tmp_path.glob("*/report.json")).read_text(encoding="utf-8"))
    assert "wrong_api_host" in [f["check_id"] for f in report["findings"]]
    assert "Report written to" in proc.stdout


@pytest.mark.browser
def test_demo_broken_none_exits_0(tmp_path: Path) -> None:
    proc = run_cli("--broken", "none", "--out", str(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(list(tmp_path.glob("*/report.html"))) == 1


def test_servers_stop_when_the_check_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[str] = []

    def boom(cfg: demo.Config, out_dir: str, **kwargs: object) -> int:
        seen.append(cfg.local_url)
        raise RuntimeError("boom")

    monkeypatch.setattr(demo, "run_config", boom)
    with pytest.raises(RuntimeError):
        demo.run_demo("wrong_host", str(tmp_path))
    parts = urlsplit(seen[0])
    with pytest.raises(OSError):
        socket.create_connection((parts.hostname, parts.port), timeout=2).close()
