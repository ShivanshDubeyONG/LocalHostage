"""What to do about an address: a request that went to the wrong host, or a host the scan read in a deployed script.

A script that contains an address and a page that asked for it are two different records, and the wording keeps them apart.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from localhostage.config import is_loopback_url
from localhostage.dashboard.advice import RETEST, Advice, and_step
from localhostage.dashboard.evidence_links import request_row
from localhostage.dashboard.run_data import RunData
from localhostage.dashboard.run_events import named_hosts, quotes_a_local_url
from localhostage.dashboard.run_words import Code, Link, Phrase, first_sentence, url_text


def built_file(hosts: set[str], data: RunData) -> str | None:
    """The deployed script that names one of these hosts, '' when the scan did not say which script, None when it found none."""
    scripts = {r.url for v in data.variants for run in v["runs"].values() if run for r in run.requests if r.resource_type == "script"}
    for f in data.report.get("findings", []):
        if f.get("check_id") in ("unexpected_api_host", "localhost_in_bundle") and named_hosts(f) & hosts:
            files = [str(e.get("ref", "")) for e in f.get("evidence", []) if hosts & named_hosts({**f, "evidence": [e]})]
            return next((u for u in files if u in scripts), "")
    return None


def _written_in(file: str, data: RunData) -> Phrase:
    return (Code(url_text(file, data.site("live"))),) if file else ("the deployed JavaScript",)


def wrong_host(f: dict[str, Any], data: RunData) -> Advice:
    hosts, expected = named_hosts(f), str(data.report["config"].get("expected_api_host") or "")
    file = built_file(hosts, data)
    called = Code(" and ".join(sorted(hosts)))
    if file is None:
        look: Phrase = ("Check the API URL the live frontend is configured with. It should point to ", Code(expected), ".")
        unknown: Phrase = ("Where the frontend gets ", called, " from. The scan reported no built file that names it.",)
    else:
        look = ("Set the frontend's API URL to ", Code(expected), " for the live build, then rebuild and redeploy. ", called, " is written in ", *_written_in(file, data), ".")
        unknown = ("Which setting put it there.",)
    variant = data.about(f)
    row = next((r for e in f["evidence"] if (r := request_row(variant, e))), None) if variant else None
    request: Phrase = ("send ", Code(f"{row['live'].method} {urlsplit(row['live'].url).path}")) if row else ("send its API requests",)
    return Advice(look, unknown, (RETEST, ": the same interaction should ", *request, " to ", Code(expected), *and_step(data.runs(f)["live"]), "."))


def localhost_request(f: dict[str, Any], data: RunData) -> Advice:
    """The browser saw the live page ask for an address on this machine."""
    hosts = named_hosts(f)
    file, called = built_file(hosts, data), Code(" and ".join(sorted(hosts)))
    verify: Phrase = (RETEST, ": the live page should send this request to the deployed API", *and_step(data.runs(f)["live"]), ".")
    if file is None:
        return Advice(("Find where the live frontend gets ", called, " from. It should use the address of the deployed API.",),
                      ("Which setting it comes from. The static scan did not read it as an address in a deployed script.",), verify)
    return Advice(("Set the API URL for the live build, then rebuild and redeploy. ", called, " is written in ", *_written_in(file, data), "."),
                  ("Which setting put it there.",), verify)


def _asked_localhost(data: RunData) -> bool:
    own = urlsplit(data.site("live")).netloc
    lives = [v["runs"]["live"] for v in data.variants if v["runs"]["live"]]
    return any(is_loopback_url(r.url) and urlsplit(r.url).netloc != own for run in lives for r in run.requests)


def built_localhost(f: dict[str, Any], data: RunData) -> Advice:
    if not quotes_a_local_url(f):
        return Advice((Link("Retest this run", "retest"), ". The quoted code only mentions the word localhost, and the scan that made this finding counted any mention.",),
                      ("Whether anything is wrong. No localhost URL was recorded.",), (RETEST, ": the current scan only reports localhost URLs."))
    unknown = "" if _asked_localhost(data) else "Whether the page uses it. In this run the live page sent no request to localhost."
    return Advice((first_sentence(f.get("suggested_fix")),), (unknown,) if unknown else (),
                  (RETEST, ": the scan should find no localhost endpoint in the live build."))


def built_host(f: dict[str, Any], data: RunData) -> Advice:
    wanted = str(data.report["config"].get("expected_api_host") or "")
    unknown: Phrase = ("Whether the app uses it. This run recorded no API request to another host.",) if wanted else ()
    return Advice((first_sentence(f.get("suggested_fix")),), unknown, (RETEST, ": the scan should find ", Code(wanted), " in the live build."))
