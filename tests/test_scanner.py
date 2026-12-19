import socket

import pytest

from localhostage.demo_apps.harness import running_app
from localhostage.scanner import (
    ScanError,
    find_local_refs,
    find_script_urls,
    find_urls,
    scan,
)

PAGE = "http://example.com/app/index.html"


def test_script_urls_all_src_forms() -> None:
    html = """
    <script src="main.js"></script>
    <script src="/root.js"></script>
    <script src="//cdn.example.org/lib.js"></script>
    <script src="https://other.com/x.js"></script>
    <script src="../up.js"></script>
    <script src="data:text/javascript,1"></script>
    <script>inline()</script>
    <script src=""></script>
    <script src="main.js"></script>
    """
    assert find_script_urls(html, PAGE) == [
        "http://example.com/app/main.js",
        "http://example.com/root.js",
        "http://cdn.example.org/lib.js",
        "https://other.com/x.js",
        "http://example.com/up.js",
    ]


def test_protocol_relative_uses_page_scheme() -> None:
    urls = find_script_urls('<script src="//a.com/x.js"></script>', "https://site.com/")
    assert urls == ["https://a.com/x.js"]


def test_local_refs_both_hosts_with_snippet() -> None:
    text = 'const a = "http://localhost:3000/api";\nconst b = "http://127.0.0.1:8000/x";'
    refs = find_local_refs(text, "f.js")
    assert [r.host for r in refs] == ["localhost", "127.0.0.1"]
    assert "http://localhost:3000/api" in refs[0].snippet
    assert "\n" not in refs[0].snippet
    assert refs[0].file == "f.js"


def test_local_refs_ignores_lookalikes() -> None:
    assert find_local_refs("my-localhost-thing notlocalhost 1127.0.0.12", "f.js") == []


def test_snippet_is_short() -> None:
    refs = find_local_refs("x" * 500 + " localhost " + "y" * 500, "f.js")
    assert len(refs[0].snippet) < 120


def test_find_urls_distinct_and_trimmed() -> None:
    text = 'a("https://api.x.com/v1"); b("https://api.x.com/v1"); see https://y.org/z.'
    assert find_urls(text) == ["https://api.x.com/v1", "https://y.org/z"]


def test_find_urls_none() -> None:
    assert find_urls("var x = '/relative/path';") == []


def test_scan_good_fixture() -> None:
    with running_app("good") as app:
        result = scan(app.frontend + "/")
    assert [b.url for b in result.bundles] == [app.frontend + "/app.js"]
    assert result.bundles[0].size > 0
    # the good app bakes its API url, which is a 127.0.0.1 address in tests
    assert result.urls == [app.api]
    assert [r.host for r in result.local_refs] == ["127.0.0.1"]


def test_scan_baked_localhost() -> None:
    with running_app("baked") as app:
        result = scan(app.frontend + "/")
    assert len(result.bundles) == 1
    assert [r.host for r in result.local_refs] == ["localhost"]
    assert "http://localhost:3000/api" in result.local_refs[0].snippet
    assert result.urls == ["http://localhost:3000/api", "https://cdn.example.com/lib.js?v=1"]


def test_scan_missing_script_says_what_to_fix() -> None:
    with running_app("missing_script") as app:
        with pytest.raises(ScanError) as e:
            scan(app.frontend + "/")
    msg = str(e.value)
    assert "404" in msg and "/gone.js" in msg and "deployed" in msg


def test_scan_unreachable_page() -> None:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens on this port now
    # on Windows a refused connection shows up as a timeout, so either message is fine
    with pytest.raises(ScanError, match="server is running"):
        scan(f"http://127.0.0.1:{port}/", timeout=2)


def test_scan_rejects_url_without_scheme() -> None:
    with pytest.raises(ScanError, match="http"):
        scan("localhost:5173")
