"""The two lines a list says about a run, and the short names of routes."""
from __future__ import annotations

from typing import Any

import pytest

from localhostage.checks.network import check_cors_blocked, check_http_error_status, check_wrong_api_host
from localhostage.checks.page import check_document_status_differs, check_page_error_live
from localhostage.config import Config
from localhostage.document_status import document_status_finding
from localhostage.route_name import route_note, route_title
from localhostage.run_outcome import outcome

LIVE = "https://shop.example"


def problem(side: str, error: str) -> str:
    return f"Could not open the {side} URL http://a.example: Page.goto: {error}. Check that the server is running and the URL is right."


def report(*findings: Any, verdict: str = "fail", **fields: Any) -> dict[str, Any]:
    return {"verdict": verdict, "config": {"live_url": LIVE}, "findings": [f if isinstance(f, (dict, str)) else f.to_dict() for f in findings], **fields}


# ---- routes ----

@pytest.mark.parametrize("route, title, note", [
    ("/hotels/?location=Goa&check_in=2027-01-10&check_out=2027-01-12&guests=2", "Hotels", "/hotels/ · location=Goa +3"),
    ("/", "Front page", ""),
    ("", "Front page", ""),
    ("/?ref=mail", "Front page", "ref=mail"),
    ("/index.html", "Front page", "/index.html"),
    ("/about.html", "About", "/about.html"),
    ("/rooms/deluxe-suite", "Rooms / Deluxe suite", "/rooms/deluxe-suite"),
    ("/shop/winter/coats/42", "Coats / 42", "/shop/winter/coats/42"),
    ("/womens-outerwear/waterproof-insulated-jackets", "Waterproof insulated jackets", "/womens-outerwear/waterproof-insulated-jackets"),
    ("/caf%C3%A9_menu", "Café menu", "/caf%C3%A9_menu"),
    ("/#/cart?step=2", "Cart", "/cart · step=2"),
    ("/faq#shipping", "Faq", "/faq"),
    ("https://other.example/sign-in", "Sign in", "other.example/sign-in"),
    ("http://[bad", "Http: / [bad", "http://[bad"),
])
def test_a_route_gets_a_name_and_a_short_address(route: str, title: str, note: str) -> None:
    assert (route_title(route), route_note(route)) == (title, note)


def test_long_routes_are_cut() -> None:
    route = "/" + "waterproof-insulated-jacket-" * 6 + "?" + "size=" + "m" * 80 + "&x=1"
    assert len(route_title(route)) <= 36 and len(route_note(route)) <= 100 and route_note(route).endswith("… +1")


# ---- what happened ----

@pytest.mark.parametrize("problems, said", [
    # each error is what Playwright's Chromium said when that failure was set up on loopback
    ([problem("live", "Timeout 2000ms exceeded")], ("Live did not open", "Timed out")),
    ([problem("local", "net::ERR_CONNECTION_REFUSED at http://a.example/")], ("Local did not open", "Connection refused")),
    ([problem("live", "net::ERR_CERT_AUTHORITY_INVALID at https://a.example/")], ("Live did not open", "Certificate not trusted")),
    ([problem("live", "net::ERR_SSL_PROTOCOL_ERROR at https://a.example/")], ("Live did not open", "No HTTPS on this port")),
    ([problem("local", "net::ERR_CONNECTION_REFUSED at x"), problem("live", "net::ERR_NAME_NOT_RESOLVED at y")],
     ("Local and live did not open", "Local connection refused, live host not found")),
    ([problem("local", "net::ERR_CONNECTION_REFUSED at x"), problem("live", "net::ERR_CONNECTION_REFUSED at y")],
     ("Local and live did not open", "Connection refused on both sides")),
    ([problem("local", "net::ERR_CONNECTION_REFUSED at x")] * 2, ("Local did not open", "Connection refused")),
    ([problem("live", "net::ERR_SOMETHING_NEW at x")], ("Live did not open", "")),
    (["Variant 'a': step 2 (click #go) failed on both local and live: Timeout 10ms exceeded."], ("One side could not be opened", "")),
    ([], ("One side could not be opened", "")), (None, ("One side could not be opened", "")), ([3], ("One side could not be opened", "")),
])
def test_a_blocked_run_names_the_side_and_the_reason_it_recorded(problems: object, said: tuple[str, str]) -> None:
    assert outcome(report(verdict="blocked", problems=problems)) == said


def test_an_incomplete_run_names_the_steps_that_did_not_run() -> None:
    skipped = ["variant 'a': steps 3-4 not run on local or live (it stopped at step 2, click #go: Timeout)"]
    assert outcome(report(verdict="incomplete", scope={"skipped": skipped})) == ("Part of the flow was not compared", "Steps 3-4 not run on local or live")
    assert outcome(report(verdict="incomplete")) == ("Part of the flow was not compared", "")


def test_a_pass_says_what_it_covered() -> None:
    assert outcome(report(verdict="pass", scope={"summary": "1 route checked · 0 interactions executed"})) == ("No differences found", "1 route · 0 interactions")
    assert outcome(report(verdict="pass")) == ("No differences found", "")


@pytest.mark.parametrize("local, live, said", [
    (200, 500, ("Live returned HTTP 500", "Local returned HTTP 200")),
    (503, 200, ("Local returned HTTP 503", "Live returned HTTP 200")),
    (500, 500, ("Both sides returned HTTP 500", "")),
    (502, 500, ("Local returned HTTP 502, live HTTP 500", "")),
])
def test_a_page_load_says_both_statuses(local: int, live: int, said: tuple[str, str]) -> None:
    from tests.test_run_result import goto, pair
    assert outcome(report(document_status_finding(pair([goto("local", local)], [goto("live", live)])))) == said


def test_other_findings_say_what_they_are_about_and_how_many_more_there_are() -> None:
    from tests.test_run_result import CONFIG, goto, pair
    from tests.test_next_steps import API_CONFIG, call, wrong_host
    p = pair([goto("local")], [goto("live", 404)], errors=([], ["Cannot read properties of null (reading 'price')\n    at total (app.js:1:2)"]))
    missing, crash = check_document_status_differs(p, CONFIG)[0], check_page_error_live(p, CONFIG)[0]
    assert outcome(report(missing)) == ("Live returned HTTP 404", "Local returned HTTP 200")
    assert outcome(report(crash)) == ("JavaScript error on live only", "Cannot read properties of null (reading 'price')")
    assert outcome(report(missing, crash))[1] == "Local returned HTTP 200 · 1 more finding"
    call(p, "local", "GET", "http://127.0.0.1:5173/api/search", 200)
    call(p, "live", "GET", f"{LIVE}/api/search?q=rice", 500)
    assert outcome(report(*check_http_error_status(p, CONFIG))) == ("A request failed on live only", "/api/search")
    blocked, _ = wrong_host(None)
    both = [*check_cors_blocked(blocked, API_CONFIG), *check_wrong_api_host(blocked, API_CONFIG)]
    assert outcome(report(*both)) == ("Live app calls an unexpected API host", "old-api.example/search · 1 more finding"), "the run's page leads with the host too"


def test_odd_reports_still_get_a_line() -> None:
    assert outcome(report("junk", {"check_id": "x"})) == ("x", "")
    assert outcome({"verdict": "fail", "findings": [{"check_id": "document_http_error", "title": "T", "evidence": [3, {"side": "live"}]}]}) == ("T", "")
    assert outcome(report({"title": "T", "evidence": [{"side": "live", "kind": "request", "ref": "http://[bad"}]})) == ("T", "")
