from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

import httpx

LOCAL_RE = re.compile(r"(?<![\w-])(localhost|127\.0\.0\.1)(?![\w-])")
URL_RE = re.compile(r"https?://[^\s\"'`<>\\()\[\]{}]+")
SNIPPET_RADIUS = 40


class ScanError(Exception):
    pass


@dataclass
class BundleFile:
    url: str
    size: int  # bytes


@dataclass
class LocalRef:
    file: str  # bundle url
    host: str  # "localhost" or "127.0.0.1"
    snippet: str


@dataclass
class ScanResult:
    page_url: str
    bundles: list[BundleFile] = field(default_factory=list)
    local_refs: list[LocalRef] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)  # distinct, in order found


class _ScriptSrcParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.srcs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            src = dict(attrs).get("src")
            if src and src.strip():
                self.srcs.append(src.strip())


def find_script_urls(html: str, page_url: str) -> list[str]:
    """Absolute http(s) URLs of every <script src>, deduplicated, in page order."""
    parser = _ScriptSrcParser()
    parser.feed(html)
    base = httpx.URL(page_url)
    found: list[str] = []
    for src in parser.srcs:
        url = base.join(src)  # handles relative, root-relative and //host forms
        if url.scheme in ("http", "https") and str(url) not in found:
            found.append(str(url))
    return found


def find_local_refs(text: str, file: str) -> list[LocalRef]:
    refs = []
    for m in LOCAL_RE.finditer(text):
        start = max(0, m.start() - SNIPPET_RADIUS)
        snippet = " ".join(text[start : m.end() + SNIPPET_RADIUS].split())
        refs.append(LocalRef(file=file, host=m.group(1), snippet=snippet))
    return refs


def find_urls(text: str) -> list[str]:
    urls: list[str] = []
    for raw in URL_RE.findall(text):
        url = raw.rstrip(".,;:")
        if url not in urls:
            urls.append(url)
    return urls


def _get(client: httpx.Client, url: str, what: str) -> httpx.Response:
    try:
        response = client.get(url)
    except httpx.TimeoutException:
        raise ScanError(
            f"Timed out fetching {what} {url}. Check that the server is running and the URL is right, "
            "or raise --timeout."
        )
    except httpx.TooManyRedirects:
        raise ScanError(f"The {what} {url} redirects in a loop. Check the redirect rules on the server.")
    except httpx.InvalidURL as e:
        raise ScanError(f"The {what} URL {url} is not valid ({e}). Check the URL in the config.")
    except httpx.HTTPError as e:
        raise ScanError(f"Could not fetch {what} {url} ({type(e).__name__}). Check the URL and that the server is running.")
    if response.status_code >= 400:
        raise ScanError(f"Got HTTP {response.status_code} for {what} {url}. Check that the file is deployed at that path.")
    return response


def scan(page_url: str, timeout: float = 10.0) -> ScanResult:
    if not page_url.startswith(("http://", "https://")):
        raise ScanError(f"Scan URL must start with http:// or https://, got {page_url!r}.")
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        page = _get(client, page_url, "page")
        content_type = page.headers.get("content-type", "")
        if "html" not in content_type.lower():
            raise ScanError(
                f"{page_url} did not return an HTML page (Content-Type: {content_type or 'none'}). "
                "Point live_url at the page of your site, not at an API or a file."
            )
        # after redirects, relative script paths resolve against the final URL
        final_url = str(page.url)
        result = ScanResult(page_url=final_url)
        for script_url in find_script_urls(page.text, final_url):
            body = _get(client, script_url, "script")
            result.bundles.append(BundleFile(url=script_url, size=len(body.content)))
            result.local_refs += find_local_refs(body.text, script_url)
            for url in find_urls(body.text):
                if url not in result.urls:
                    result.urls.append(url)
    return result
