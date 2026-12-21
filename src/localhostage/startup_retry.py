"""Opt-in: retry the first live page load once when it timed out or got a 502, 503 or 504.

Both attempts are kept as they happened. This does not say why the first one failed;
a 429, a plain 500 or a wrong page are never retried, because waiting would not tell us anything.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from playwright.sync_api import Response
from playwright.sync_api import TimeoutError as PlaywrightTimeout

RETRY_DELAY_S = 3.0
RETRY_STATUSES = frozenset({502, 503, 504})

OK, HTTP_ERROR, TIMEOUT, ERROR = "ok", "http_error", "timeout", "error"


@dataclass
class Attempt:
    number: int  # 1 is the first navigation, 2 the retry
    outcome: str  # ok, http_error (a 4xx/5xx answer), timeout, or error (anything else Playwright raised)
    status: int | None = None
    elapsed_ms: float = 0.0  # from calling goto until it answered or gave up; the wait before a retry is not included


def _outcome(status: int) -> str:
    return OK if status < 400 else HTTP_ERROR


def _attempt(number: int, goto: Callable[[], Response | None], attempts: list[Attempt]) -> Response | None:
    started = time.monotonic()
    try:
        response = goto()
    except PlaywrightTimeout:
        attempts.append(Attempt(number, TIMEOUT, None, _ms(started)))
        raise
    except Exception:
        attempts.append(Attempt(number, ERROR, None, _ms(started)))
        raise
    status = response.status if response is not None else None
    outcome = _outcome(status) if status is not None else OK
    attempts.append(Attempt(number, outcome, status, _ms(started)))
    return response


def _ms(started: float) -> float:
    return round((time.monotonic() - started) * 1000, 1)


def should_retry(attempt: Attempt) -> bool:
    return attempt.outcome == TIMEOUT or attempt.status in RETRY_STATUSES


def goto_with_retry(
    goto: Callable[[], Response | None], attempts: list[Attempt], cancel: Callable[[], None] = lambda: None
) -> Response | None:
    """Run `goto`; if the first try is eligible, wait RETRY_DELAY_S and run it once more.

    Each try is appended to `attempts`. The result is the last try's: its response, or its exception.
    `cancel` runs after a timeout: Chromium keeps the timed-out navigation pending, and a second goto
    to the same URL then fails at once with ERR_ABORTED without sending a request.
    """
    try:
        response = _attempt(1, goto, attempts)
    except PlaywrightTimeout:
        cancel()
    else:
        if not should_retry(attempts[-1]):
            return response
    time.sleep(RETRY_DELAY_S)
    return _attempt(2, goto, attempts)
