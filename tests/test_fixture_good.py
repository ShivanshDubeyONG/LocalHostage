import socket
import threading
from urllib.parse import urlparse

import httpx

from localhostage.demo_apps.harness import running_app


def test_api_answer_depends_on_q() -> None:
    with running_app("good") as app:
        a = httpx.get(app.api + "/answer", params={"q": "cats"}).json()
        b = httpx.get(app.api + "/answer", params={"q": "dogs"}).json()
    assert a["answer"] != b["answer"]
    assert "cats" in a["answer"]


def test_api_sends_cors_headers() -> None:
    with running_app("good") as app:
        r = httpx.get(app.api + "/answer", params={"q": "x"}, headers={"Origin": "http://other"})
    assert r.headers["access-control-allow-origin"] == "*"


def test_page_has_elements_and_baked_api_url_matches_api_port() -> None:
    with running_app("good") as app:
        page = httpx.get(app.frontend + "/")
        js = httpx.get(app.frontend + "/app.js")
    for element_id in ("q", "ask", "answer"):
        assert 'id="' + element_id + '"' in page.text
    assert 'const API_BASE = "' + app.api + '";' in js.text
    assert "__API_URL__" not in js.text
    assert urlparse(app.api).port != urlparse(app.frontend).port


def test_unknown_paths_are_404() -> None:
    with running_app("good") as app:
        assert httpx.get(app.frontend + "/nope.js").status_code == 404
        assert httpx.get(app.frontend + "/..%2Fharness.py").status_code == 404
        assert httpx.get(app.api + "/nope").status_code == 404


def test_servers_shut_down_and_free_their_ports() -> None:
    before = threading.active_count()
    with running_app("good") as app:
        ports = [urlparse(app.frontend).port, urlparse(app.api).port]
    for port in ports:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))  # raises if something still holds the port
    assert threading.active_count() <= before
