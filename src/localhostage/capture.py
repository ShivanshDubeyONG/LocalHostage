from __future__ import annotations

import time
from dataclasses import dataclass, field

from playwright.sync_api import ConsoleMessage, Page, Request, Response
from playwright.sync_api import Error as PlaywrightError

PREVIEW_BYTES = 2048
BODY_TYPES = {"fetch", "xhr"}
KEPT_HEADERS = [
    "content-type",
    "content-length",
    "cache-control",
    "location",
    "access-control-allow-origin",
]


@dataclass
class RequestRecord:
    method: str
    url: str
    resource_type: str
    status: int | None = None  # None when no response arrived
    duration_ms: float | None = None
    failure: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    body_preview: str = ""
    body_truncated: bool = False


@dataclass
class ConsoleRecord:
    type: str
    text: str


def make_preview(body: bytes) -> tuple[str, bool]:
    text = body[:PREVIEW_BYTES].decode("utf-8", errors="replace")
    return text, len(body) > PREVIEW_BYTES


def _is_json(headers: dict[str, str]) -> bool:
    return "json" in headers.get("content-type", "").lower()


class Recorder:
    """Collects page events. Attach before the first goto."""

    def __init__(self) -> None:
        self.requests: list[RequestRecord] = []
        self.console: list[ConsoleRecord] = []
        self.page_errors: list[str] = []
        self._by_request: dict[Request, tuple[RequestRecord, float]] = {}

    def attach(self, page: Page) -> None:
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfinished", self._on_finished)
        page.on("requestfailed", self._on_failed)
        page.on("console", self._on_console)
        page.on("pageerror", lambda e: self.page_errors.append(str(e)))

    def _on_request(self, req: Request) -> None:
        rec = RequestRecord(req.method, req.url, req.resource_type)
        self.requests.append(rec)
        self._by_request[req] = (rec, time.monotonic())

    def _on_response(self, resp: Response) -> None:
        # Chromium can abort a request after its response arrived (a 404 script, say);
        # keep the status, requestfailed only says net::ERR_ABORTED
        entry = self._by_request.get(resp.request)
        if entry is not None:
            entry[0].status = resp.status

    def _finish(self, req: Request) -> RequestRecord | None:
        entry = self._by_request.get(req)
        if entry is None:
            return None
        rec, started = entry
        rec.duration_ms = round((time.monotonic() - started) * 1000, 1)
        return rec

    def _on_finished(self, req: Request) -> None:
        rec = self._finish(req)
        resp = req.response()
        if rec is None or resp is None:
            return
        rec.status = resp.status
        rec.headers = {k: v for k, v in resp.headers.items() if k in KEPT_HEADERS}
        if rec.resource_type in BODY_TYPES and _is_json(rec.headers):
            try:
                rec.body_preview, rec.body_truncated = make_preview(resp.body())
            except PlaywrightError:
                pass  # body not available (for example a redirect); the preview stays empty

    def _on_failed(self, req: Request) -> None:
        rec = self._finish(req)
        if rec is not None:
            rec.failure = req.failure or "unknown failure"

    def _on_console(self, msg: ConsoleMessage) -> None:
        self.console.append(ConsoleRecord(msg.type, msg.text))
