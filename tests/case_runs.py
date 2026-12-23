"""Runs of small local sites, one per situation a result page has to explain. Nothing here leaves this machine.

The deployed side listens on 127.0.0.2 and its CDN on 127.0.0.3. Those are loopback too, but LocalHostage only takes
localhost and 127.0.0.1 for the developer's own machine, so it treats them as a deployed site without being told to.
"""
from __future__ import annotations

import socket
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from localhostage.check_cmd import run_pipeline
from localhostage.config import Config, is_loopback_url
from localhostage.flow import Flow, Step, Variant
from localhostage.quick_check import quick_config, quick_flow
from tests.test_quick_check_browser import PAGE, Handler, Site

# the validator badge in Swagger UI skips its request when the spec is on localhost; the bundle never calls localhost
GUARD_JS = (
    b'const ValidationURL=s=>!(!s||s.indexOf("localhost")>=0||s.indexOf("127.0.0.1")>=0||"none"===s);'
    b'window.ui=()=>{document.querySelector("#swagger-ui").textContent=ValidationURL(location.href)?"badge":"Swagger UI"};'
)
CRASH_JS = b'document.querySelector("#go").onclick=()=>{document.querySelector("#results").textContent=window.api.results.length}'
WORKS_JS = b'document.querySelector("#go").onclick=()=>{const p=document.createElement("p");p.id="done";p.textContent="2 results";document.body.append(p)}'
SEARCH = b"<html><body><h1>Search</h1><button id='go'>Search</button><p id='results'></p><script src='/app.js'></script></body></html>"


DEPLOYED, CDN = "127.0.0.2", "127.0.0.3"


class DeployedSite(Site):
    def __init__(self, routes: dict[str, tuple[int, bytes]], host: str) -> None:
        ThreadingHTTPServer.__init__(self, (host, 0), Handler)
        self.routes = routes

    @property
    def url(self) -> str:
        return "http://{}:{}".format(*self.server_address)


def serve(routes: dict[str, tuple[int, bytes]], host: str = "") -> Site:
    site = DeployedSite(routes, host) if host else Site(routes)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


def docs_site(cdn: Site, host: str = "") -> Site:
    """/docs as FastAPI serves it: a page whose only bundle comes from another origin."""
    page = f"<html><head><title>API docs</title></head><body><div id='swagger-ui'></div><script src='{cdn.url}/swagger-ui-bundle.js'></script><script>ui()</script></body></html>"
    return serve({"/docs": (200, page.encode())}, host)


def dead_url() -> str:
    """An address on this machine that refuses connections."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


def quick_run(out: Path, local: str, live: str, path: str) -> Path:
    return run_pipeline(quick_config(local, live, path), str(out), timeout_s=3, flow=quick_flow(path), quick_path=path)[2].parent


def search_flow(done: str = "#done") -> Flow:
    steps = [Step("goto", {"value": "/search"}), Step("click", {"value": "#go"}), Step("wait_for", {"value": done})]
    return Flow(name="search", steps=steps, variants=[Variant("default")])


def flow_run(out: Path, local: str, live: str, flow: Flow) -> Path:
    cfg = Config(local_url=local, live_url=live, flow="search.flow.yaml", live_is_remote=not is_loopback_url(live))
    # a saved flow is read from a file; here it is given, and the empty file only has to exist
    return run_pipeline(cfg, str(out), timeout_s=2, flow=flow)[2].parent


SEARCH_WORKS = {"/search": (200, SEARCH), "/app.js": (200, WORKS_JS), "/": (200, PAGE)}
SEARCH_CRASHES = {"/search": (200, SEARCH), "/app.js": (200, CRASH_JS), "/": (200, PAGE)}
