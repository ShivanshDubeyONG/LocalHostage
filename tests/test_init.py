import pytest

from localhostage.cli import main
from localhostage.config import load_config
from localhostage.flow import load_flow


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_creates_both_files(folder, capsys):
    assert main(["init"]) == 0
    assert (folder / "localhostage.yaml").is_file()
    assert (folder / "flows" / "example.flow.yaml").is_file()
    assert "Created" in capsys.readouterr().out


def test_generated_files_load_with_real_loaders(folder):
    main(["init"])
    cfg = load_config("localhostage.yaml")
    flow = load_flow(cfg.flow)
    assert cfg.live_is_remote
    assert flow.steps and flow.variants


def test_prints_next_steps(folder, capsys):
    main(["init"])
    out = capsys.readouterr().out
    assert "Next steps" in out
    assert "localhostage.yaml" in out
    assert "localhostage check" in out


def test_works_when_flows_folder_exists(folder):
    (folder / "flows").mkdir()
    assert main(["init"]) == 0
    assert (folder / "flows" / "example.flow.yaml").is_file()


@pytest.mark.parametrize("existing", ["localhostage.yaml", "flows/example.flow.yaml"])
def test_refuses_when_a_file_exists(folder, capsys, existing):
    target = folder / existing
    target.parent.mkdir(exist_ok=True)
    target.write_text("mine: true\n", encoding="utf-8")
    assert main(["init"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error:")
    assert existing in err
    assert "Traceback" not in err
    assert target.read_text(encoding="utf-8") == "mine: true\n"
    # the other file must not have been written
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert files == {existing}


def test_second_run_refuses_and_keeps_edits(folder, capsys):
    main(["init"])
    cfg = folder / "localhostage.yaml"
    cfg.write_text("edited\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["init"]) == 2
    assert cfg.read_text(encoding="utf-8") == "edited\n"
    assert "Next steps" not in capsys.readouterr().out
