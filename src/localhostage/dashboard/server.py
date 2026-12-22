"""The dashboard HTTP server: loopback only, fixed routes, validated form input, no scripts in the pages.

Every request must name this server in its Host header (so another site cannot reach it through
DNS rebinding). Every POST must come from one of its own pages: same Origin and the form token.
"""
from __future__ import annotations

import hmac
import secrets
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from localhostage.config import ConfigError
from localhostage.dashboard import pages
from localhostage.dashboard.jobs import DONE, FAILED, RUNNING, JobBusy, JobRunner, demo_work, quick_check_work, retest_work, saved_flow_work
from localhostage.dashboard.progress import Progress, phase_rows
from localhostage.dashboard.run_view import TABS, run_context
from localhostage.dashboard.saved_flows import find_saved_flows, pick_saved_flow
from localhostage.dashboard.summary import SUMMARY_PATH, summary_download
from localhostage.demo import valid_name
from localhostage.demo_catalog import demo_title
from localhostage.export_cmd import ExportError
from localhostage.quick_check import DEFAULT_PATH, check_path
from localhostage.runs import RUN_NAME, RunsError, list_run_dirs, load_report

HOST = "127.0.0.1"
MAX_FORM_BYTES = 8 * 1024
DRAIN_BYTES = 64 * 1024  # bodies up to this size are read and refused politely; larger ones get the connection closed
MIN_TIMEOUT_S, MAX_TIMEOUT_S, DEFAULT_TIMEOUT_S = 1.0, 300.0, 30.0
FILE_TYPES = {".png": "image/png", ".html": "text/html; charset=utf-8"}
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'; "
       "frame-ancestors 'none'; base-uri 'none'")
TAB_NAMES = [t for t, _ in TABS]


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, out_dir: Path, flows_dir: Path, port: int) -> None:
        super().__init__((HOST, port), DashboardHandler)
        self.out_dir = out_dir
        self.flows_dir = flows_dir
        self.jobs = JobRunner()
        self.token = secrets.token_urlsafe(24)
        self.hosts = {f"{HOST}:{self.server_port}", f"localhost:{self.server_port}"}

    def run_dir(self, name: str) -> Path | None:
        """A run folder by name, only if it is one the runs folder really lists."""
        if not RUN_NAME.fullmatch(name):
            return None
        try:
            return next((d for d in list_run_dirs(self.out_dir) if d.name == name), None)
        except RunsError:
            return None


def parse_timeout(text: str) -> float:
    try:
        value = float(text or DEFAULT_TIMEOUT_S)
    except ValueError:
        raise ConfigError(f"Timeout must be a number of seconds, got {text!r}.") from None
    if not MIN_TIMEOUT_S <= value <= MAX_TIMEOUT_S:
        raise ConfigError(f"Timeout must be between {MIN_TIMEOUT_S:g} and {MAX_TIMEOUT_S:g} seconds.")
    return value


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer

    def log_message(self, format: str, *args: object) -> None:
        pass

    # responses

    def _send(self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8",
              download: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")  # "no-referrer" would make the form Origin "null"
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _page(self, template: str, status: int = 200, **context: Any) -> None:
        context.setdefault("token", self.server.token)
        job = self.server.jobs.running()
        self._send(status, pages.render(template, running_job=job, **context).encode("utf-8"))

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _error(self, status: int, message: str) -> None:
        self._page("message", status, title=f"Error {status}", message=message)

    # checks

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in self.server.hosts

    def _post_ok(self, form: dict[str, str]) -> bool:
        origin = self.headers.get("Origin", "")
        if origin not in {f"http://{h}" for h in self.server.hosts}:
            return False
        return hmac.compare_digest(form.get("token", ""), self.server.token)

    def _form(self) -> dict[str, str] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= DRAIN_BYTES:
            self.close_connection = True  # the unread body must not be parsed as the next request
            return None
        # read the body even when it is refused: answering first can reset the connection on Windows
        body = self.rfile.read(length)
        if length > MAX_FORM_BYTES:
            return None
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/x-www-form-urlencoded":
            return None
        fields = parse_qs(body.decode("utf-8", "replace"), max_num_fields=20)
        return {k: v[0].strip() for k, v in fields.items()}

    # GET

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(400, b"Unknown Host header.", "text/plain")
        path = unquote(urlsplit(self.path).path)
        parts = [p for p in path.split("/") if p]
        if path == "/":
            return self._home()
        if parts == ["history"]:
            project, demo = pages.split_runs(self.server.out_dir)
            return self._page("history", days=pages.by_day(project), demo_runs=demo)
        if parts == ["demos"]:
            _, demo = pages.split_runs(self.server.out_dir)
            return self._page("demos", demos=pages.demo_choices(), demo_runs=pages.short_days(demo, date.today()))
        if len(parts) == 2 and parts[0] == "jobs":
            return self._job(parts[1])
        if len(parts) >= 2 and parts[0] == "runs":
            return self._run(parts[1], parts[2:])
        self._error(404, "There is no page at this address.")

    def _home(self, status: int = 200, error: str = "", values: dict[str, str] | None = None) -> None:
        project, _ = pages.split_runs(self.server.out_dir)
        self._page("home", status, error=error, values=values or {"path": DEFAULT_PATH, "timeout": f"{DEFAULT_TIMEOUT_S:g}"},
                   recent=pages.short_days(project[:5], date.today()), total_runs=len(project),
                   saved=find_saved_flows(self.server.flows_dir), flows_dir=str(self.server.flows_dir))

    def _job(self, job_id: str) -> None:
        job = self.server.jobs.jobs.get(job_id)
        if job is None:
            return self._error(404, "No such run in progress. It may be from before the server restarted.")
        if job.state == DONE:
            return self._redirect(f"/runs/{job.run_name}/overview")
        phases = phase_rows(job.progress, job.state == FAILED) if job.progress else []
        self._page("job", job=job, phases=phases, refresh=job.state == RUNNING)

    def _run(self, name: str, rest: list[str]) -> None:
        run_dir = self.server.run_dir(name)
        if run_dir is None:
            return self._error(404, f"No run called {name!r} in the runs folder.")
        if not rest:
            return self._redirect(f"/runs/{name}/overview")
        if len(rest) == 1 and rest[0] in TAB_NAMES:
            try:
                report = load_report(run_dir)
            except RunsError as e:
                return self._error(500, str(e))
            return self._page("run", **run_context(report, run_dir, rest[0]))
        if rest == [SUMMARY_PATH]:
            return self._summary(run_dir)
        self._file(run_dir, rest)

    def _summary(self, run_dir: Path) -> None:
        try:
            body, name = summary_download(run_dir)
        except (RunsError, ExportError) as e:
            return self._error(422, f"No shareable summary for this run: {e}")
        self._send(200, body, "application/json; charset=utf-8", download=name)

    def _file(self, run_dir: Path, rest: list[str]) -> None:
        # only the standalone report and screenshots inside this run folder
        target = (run_dir / Path(*rest)).resolve()
        allowed = target.suffix in FILE_TYPES and (target.suffix != ".html" or rest == ["report.html"])
        if not allowed or not target.is_relative_to(run_dir.resolve()) or not target.is_file():
            return self._error(404, "That file is not part of this run.")
        self._send(200, target.read_bytes(), FILE_TYPES[target.suffix])

    # POST

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._send(400, b"Unknown Host header.", "text/plain")
        form = self._form()
        if form is None or not self._post_ok(form):
            return self._send(403, b"Refused: this form did not come from the dashboard page.", "text/plain")
        parts = [p for p in urlsplit(self.path).path.split("/") if p]
        try:
            if parts == ["check"]:
                return self._start_quick(form)
            if parts == ["flows", "run"]:
                return self._start_saved(form)
            if parts == ["demos", "run"]:
                name = form.get("name", "")
                if not valid_name(name):
                    return self._error(400, f"Unknown demo app {name!r}.")
                progress = Progress()
                return self._started(f"Demo: {demo_title(name)}", demo_work(str(self.server.out_dir), name, progress), None, progress)
            if len(parts) == 3 and parts[0] == "runs" and parts[2] == "retest":
                run_dir = self.server.run_dir(parts[1])
                if run_dir is None:
                    return self._error(404, "No such run to retest.")
                return self._started(f"Retest of {run_dir.name}", retest_work(str(self.server.out_dir), run_dir))
        except JobBusy as e:
            return self._error(409, str(e))
        self._error(404, "There is no action at this address.")

    def _started(self, label: str, work: Any, details: dict[str, str] | None = None, progress: Progress | None = None) -> None:
        job = self.server.jobs.start(label, work, details, progress)
        self._redirect(f"/jobs/{job.id}")

    def _start_quick(self, form: dict[str, str]) -> None:
        values = {k: form.get(k, "") for k in ("local", "live", "path", "timeout")}
        try:
            path = check_path(values["path"] or DEFAULT_PATH)
            timeout = parse_timeout(values["timeout"])
            progress = Progress()
            work = quick_check_work(str(self.server.out_dir), values["local"], values["live"], path, timeout, progress)
        except ConfigError as e:
            return self._home(400, str(e), values)
        details = {"local": values["local"], "live": values["live"], "path": path, "timeout": f"{timeout:g}"}
        self._started(f"Quick Check {path}", work, details, progress)

    def _start_saved(self, form: dict[str, str]) -> None:
        chosen = pick_saved_flow(self.server.flows_dir, form.get("index", ""), form.get("file", ""))
        if chosen is None:
            return self._home(400, "That saved flow is no longer in the list. Reload the page.")
        try:
            if chosen.error:
                raise ConfigError(f"{chosen.file}: {chosen.error}")
            timeout = parse_timeout(form.get("timeout", ""))
            progress = Progress()
            work = saved_flow_work(str(self.server.out_dir), self.server.flows_dir / chosen.file, timeout, progress)
        except ConfigError as e:
            return self._home(400, str(e))
        details = {"local": chosen.local_url, "live": chosen.live_url, "flow": chosen.name, "timeout": f"{timeout:g}"}
        self._started(f"Saved flow: {chosen.name}", work, details, progress)
