"""Dashboard server: loopback only, Host/Origin/token checks, fixed routes, validated input, job states."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Iterator

import httpx
import pytest

from localhostage.dashboard.jobs import FAILED, JobBusy, JobRunner
from localhostage.dashboard.server import DashboardServer, parse_timeout
from localhostage.config import ConfigError
from tests.test_index import make_run


class Dash:
    def __init__(self, server: DashboardServer) -> None:
        self.server = server
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.client = httpx.Client(base_url=self.base, follow_redirects=False)

    def get(self, path: str, **kw: object) -> httpx.Response:
        return self.client.get(path, **kw)

    def post(self, path: str, data: dict[str, str], origin: str | None = "same", token: bool = True) -> httpx.Response:
        headers = {}
        if origin == "same":
            headers["Origin"] = self.base
        elif origin:
            headers["Origin"] = origin
        if token:
            data = {**data, "token": self.server.token}
        return self.client.post(path, data=data, headers=headers)


@pytest.fixture
def dash(tmp_path: Path) -> Iterator[Dash]:
    runs = tmp_path / "runs"
    runs.mkdir()
    server = DashboardServer(runs, tmp_path, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    d = Dash(server)
    yield d
    d.client.close()
    server.shutdown()
    server.server_close()


def test_binds_to_loopback_only(dash: Dash) -> None:
    assert dash.server.server_address[0] == "127.0.0.1"


def test_home_has_the_new_check_form_and_no_scripts(dash: Dash) -> None:
    page = dash.get("/")
    assert page.status_code == 200
    for text in ('name="local"', 'name="live"', 'name="path"', "Run comparison", "Saved flows", "After deploying", 'href="/demos"'):
        assert text in page.text
    assert '<a href="/" aria-current="page">New check</a>' in page.text
    assert "<script" not in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]


def test_other_host_headers_are_refused(dash: Dash) -> None:
    # a page on another site that resolves its own name to 127.0.0.1 (DNS rebinding) sends its own Host
    assert dash.get("/", headers={"Host": "evil.example:8000"}).status_code == 400
    assert dash.get("/", headers={"Host": f"localhost:{dash.server.server_port}"}).status_code == 200


@pytest.mark.parametrize("origin, token", [(None, True), ("http://evil.example", True), ("null", True), ("same", False)])
def test_posts_without_our_origin_and_token_are_refused(dash: Dash, origin: str | None, token: bool) -> None:
    r = dash.post("/demos/run", {"name": "none"}, origin=origin, token=token)
    assert r.status_code == 403
    assert dash.server.jobs.jobs == {}


def test_json_posts_are_refused(dash: Dash) -> None:
    r = dash.client.post("/check", json={"token": dash.server.token}, headers={"Origin": dash.base})
    assert r.status_code == 403


def test_bad_quick_check_input_re_renders_the_form_with_the_error(dash: Dash) -> None:
    r = dash.post("/check", {"local": "myserver:5173", "live": "https://a.example", "path": "/s", "timeout": "30"})
    assert r.status_code == 400
    assert "Add http:// or https://" in r.text and 'value="myserver:5173"' in r.text and "--local must" not in r.text
    r = dash.post("/check", {"local": "http://localhost:1", "live": "https://a.example", "path": "//evil", "timeout": "30"})
    assert r.status_code == 400 and "single /" in r.text
    r = dash.post("/check", {"local": "http://localhost:1", "live": "https://a.example", "path": "/", "timeout": "9999"})
    assert r.status_code == 400 and "between 1 and 300" in r.text
    assert dash.server.jobs.jobs == {}


def test_oversized_posts_are_refused(dash: Dash) -> None:
    r = dash.client.post("/check", content=b"a" * 20_000, headers={"Origin": dash.base, "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 403
    assert dash.server.jobs.jobs == {}


def test_unknown_demo_and_saved_flow_index_are_refused(dash: Dash) -> None:
    assert dash.post("/demos/run", {"name": "../../etc"}).status_code == 400
    assert dash.post("/flows/run", {"index": "0", "timeout": "30"}).status_code == 400  # no configs in the folder
    assert dash.post("/flows/run", {"index": "C:/Windows/win.ini"}).status_code == 400
    assert dash.server.jobs.jobs == {}


def test_unknown_routes_and_methods_are_404(dash: Dash) -> None:
    assert dash.get("/nope").status_code == 404
    assert dash.post("/run-command", {"cmd": "dir"}).status_code == 404


def test_run_files_are_limited_to_the_report_and_screenshots(dash: Dash, tmp_path: Path) -> None:
    run = make_run(tmp_path / "runs", "20260101-100000", [])
    (run / "default" / "live").mkdir(parents=True)
    (run / "default" / "live" / "final.png").write_bytes(b"\x89PNG fake")
    (run / "replay.json").write_text("{}", encoding="utf-8")
    (tmp_path / "secret.png").write_bytes(b"secret")
    assert dash.get("/runs/20260101-100000/report.html").status_code == 200
    shot = dash.get("/runs/20260101-100000/default/live/final.png")
    assert shot.status_code == 200 and shot.headers["content-type"] == "image/png"
    assert dash.get("/runs/20260101-100000/report.json").status_code == 404
    assert dash.get("/runs/20260101-100000/replay.json").status_code == 404
    assert dash.get("/runs/20260101-100000/..%2F..%2Fsecret.png").status_code == 404
    assert dash.get("/runs/..%2Fsecret.png/overview").status_code == 404
    assert dash.get("/runs/20260109-100000/overview").status_code == 404


def test_run_tabs_render_without_run_json(dash: Dash, tmp_path: Path) -> None:
    make_run(tmp_path / "runs", "20260101-100000", [{"check_id": "x", "severity": "high", "title": "T", "summary": "S"}])
    assert dash.get("/runs/20260101-100000/").headers["location"] == "/runs/20260101-100000/overview"
    for tab in ("overview", "requests", "steps", "retest"):
        page = dash.get(f"/runs/20260101-100000/{tab}")
        assert page.status_code == 200, tab
        assert f'href="/runs/20260101-100000/{tab}" aria-current="page"' in page.text
    overview = dash.get("/runs/20260101-100000/overview").text
    assert '<h2 id="h-result">T</h2>' in overview and "No steps were recorded for this run." in overview


def test_history_separates_project_and_demo_runs(dash: Dash, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    make_run(runs, "20260101-100000", [])
    demo = make_run(runs, "20260102-100000", [])
    data = json.loads((demo / "report.json").read_text(encoding="utf-8"))
    (demo / "report.json").write_text(json.dumps({**data, "demo": {"broken": "wrong_host"}}), encoding="utf-8")
    page = dash.get("/history").text
    gallery = dash.get("/demos").text
    assert 'href="/runs/20260101-100000/overview"' in page and "20260102-100000" not in page
    assert 'href="/demos#demo-runs"' in page
    assert ">Wrong API host</a>" in gallery and 'href="/runs/20260102-100000/overview"' in gallery and "20260101-100000" not in gallery
    assert "20260101-100000" in dash.get("/").text and "20260102-100000" not in dash.get("/").text


def test_an_empty_history_offers_one_action(dash: Dash, tmp_path: Path) -> None:
    main = dash.get("/history").text.split("<main")[1].split("</main>")[0]
    assert re.findall(r'href="([^"]+)"', main) == ["/"] and "No runs yet" in main
    home = dash.get("/").text
    assert "No runs yet" in home and f"None in {tmp_path.name} yet" in home and str(tmp_path) not in home and "localhostage save-flow" in home


def test_saved_flows_are_listed_and_broken_ones_explained(dash: Dash, tmp_path: Path) -> None:
    (tmp_path / "localhostage.yaml").write_text("local_url: http://localhost:5173\nlive_url: https://a.example\nflow: f.yaml\n", encoding="utf-8")
    (tmp_path / "localhostage.bad.yaml").write_text("local_url: nope\n", encoding="utf-8")
    (tmp_path / "f.yaml").write_text("name: hotel-search\nsteps:\n  - goto: /search\n", encoding="utf-8")
    page = dash.get("/").text
    assert ">Hotel search</h3>" in page and ">Run<span" in page
    assert "localhostage.bad.yaml" in page and "Cannot use it" in page
    assert page.count(">Run<span") == 1, "a config that cannot be used has no Run button"


def test_parse_timeout() -> None:
    assert parse_timeout("") == 30.0
    assert parse_timeout("2.5") == 2.5
    for bad in ("0", "abc", "301"):
        with pytest.raises(ConfigError):
            parse_timeout(bad)


def wait_done(runner: JobRunner, job_id: str) -> None:
    for _ in range(100):
        if runner.jobs[job_id].state != "running":
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_job_runner_runs_one_at_a_time_and_keeps_errors(tmp_path: Path) -> None:
    runner = JobRunner()
    gate = threading.Event()

    def slow() -> Path:
        gate.wait(5)
        return tmp_path / "20260101-100000" / "report.json"

    job = runner.start("slow", slow)
    with pytest.raises(JobBusy, match="still going"):
        runner.start("second", slow)
    gate.set()
    wait_done(runner, job.id)
    assert runner.jobs[job.id].run_name == "20260101-100000"

    def broken() -> Path:
        raise OSError("disk full")

    failed = runner.start("broken", broken)
    wait_done(runner, failed.id)
    assert runner.jobs[failed.id].state == FAILED and runner.jobs[failed.id].error == "disk full"


def test_job_page_states(dash: Dash, tmp_path: Path) -> None:
    make_run(tmp_path / "runs", "20260101-100000", [])
    gate = threading.Event()
    job = dash.server.jobs.start("Quick Check /", lambda: (gate.wait(5), tmp_path / "runs" / "20260101-100000" / "report.json")[1])
    running = dash.get(f"/jobs/{job.id}")
    assert 'http-equiv="refresh"' in running.text and "Starting" in running.text
    assert "Running now" not in running.text  # the banner is for other pages
    assert "Running now: Quick Check /" in dash.get("/history").text
    gate.set()
    wait_done(dash.server.jobs, job.id)
    assert dash.get(f"/jobs/{job.id}").headers["location"] == "/runs/20260101-100000/overview"
    failed = dash.server.jobs.start("broken", lambda: (_ for _ in ()).throw(ValueError("bad thing")))
    wait_done(dash.server.jobs, failed.id)
    page = dash.get(f"/jobs/{failed.id}")
    assert "<strong>The run stopped</strong>" in page.text and "bad thing" in page.text and "This is not a result" in page.text
    assert 'http-equiv="refresh"' not in page.text
    assert dash.get("/jobs/nope").status_code == 404


def test_busy_runner_answers_409(dash: Dash) -> None:
    gate = threading.Event()
    dash.server.jobs.start("slow", lambda: (gate.wait(5), Path("x/y"))[1])
    try:
        r = dash.post("/demos/run", {"name": "none"})
        assert r.status_code == 409 and "still going" in r.text
    finally:
        gate.set()
    assert re.search(r"Error 409", r.text)
