"""What happened in one run, as two short lines for a list of runs. Read from report.json only, and worded like the run's own page."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from localhostage.report_html import sorted_findings
from localhostage.route_name import cut
from localhostage.run_label import blocked_sides, host, lead_finding

# findings whose title is too long for a list, or leaves out which side it was
SHORT = {
    "page_error_live": "JavaScript error on live only",
    "console_error_live": "Console error on live only",
    "http_error_status": "A request failed on live only",
    "redirect_differs": "Local and live end at different paths",
    "live_requests_localhost": "Live called localhost",
}
UNNAMED_REASON = "could not be opened"  # what blocked_sides says when the browser's reason is not a known one


def _first_upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _blocked(report: dict[str, Any]) -> tuple[str, str]:
    sides = list(dict(blocked_sides(report)).items())  # each side once, however many variants said so
    if not sides:
        return "One side could not be opened", ""
    if len(sides) == 1:
        side, why = sides[0]
        return f"{side.capitalize()} did not open", "" if why == UNNAMED_REASON else _first_upper(why)
    whys = [why for _, why in sides]
    why = f"{whys[0]} on both sides" if whys[0] == whys[1] else ", ".join(f"{side} {why}" for side, why in sides)
    return "Local and live did not open", _first_upper(why)


def _incomplete(report: dict[str, Any]) -> tuple[str, str]:
    """The scope names the steps: "variant 'a': steps 2-5 not run on live (it stopped at ...)"."""
    scope = report.get("scope")
    skipped = scope.get("skipped") if isinstance(scope, dict) else None
    first = str(skipped[0]) if isinstance(skipped, list) and skipped else ""
    return "Part of the flow was not compared", _first_upper(re.sub(r"^variant '.*?': ", "", first).split(" (", 1)[0])


def _covered(report: dict[str, Any]) -> str:
    """'1 route · 0 interactions' from the scope's '1 route checked · 0 interactions executed'."""
    scope = report.get("scope")
    return re.sub(r" (checked|executed)\b", "", str(scope.get("summary") or "")) if isinstance(scope, dict) else ""


def _statuses(evidence: list[dict[str, Any]]) -> tuple[str, str]:
    """A page load, as in "Live returned HTTP 500" over "Local returned HTTP 200"."""
    code = {e.get("side"): e["status"] for e in evidence if isinstance(e.get("status"), int)}
    bad = [side for side in ("live", "local") if code.get(side, 0) >= 400]
    if len(bad) == 2:
        same = code["local"] == code["live"]
        return (f"Both sides returned HTTP {code['live']}" if same else f"Local returned HTTP {code['local']}, live HTTP {code['live']}"), ""
    if not bad:
        return "", ""
    other = "local" if bad[0] == "live" else "live"
    return f"{bad[0].capitalize()} returned HTTP {code[bad[0]]}", f"{other.capitalize()} returned HTTP {code[other]}" if other in code else ""


def _address(url: str, live: str) -> str:
    """'/api/search' on the live site itself, 'api.example/search' anywhere else."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return cut((parts.path or "/") if parts.netloc == host(live) else f"{parts.netloc}{parts.path}", 80)


def _finding(f: dict[str, Any], live: str) -> tuple[str, str]:
    of = str(f.get("check_id") or "")
    evidence = [e for e in f.get("evidence") or [] if isinstance(e, dict)]
    title = SHORT.get(of) or str(f.get("title") or of or "Finding")
    if of.startswith("document_"):
        what, detail = _statuses(evidence)
        return (what, detail) if what else (title, "")
    first = next((e for e in evidence if e.get("side") == "live"), evidence[0] if evidence else {})
    said = str(first.get("detail") or "").split("\n", 1)[0]
    if of == "live_first_load_failed":
        status = first.get("status")
        return (f"Live returned HTTP {status} on its first load" if isinstance(status, int) else title), "The one retry loaded"
    if of == "flow_step_failed":
        return f"A step failed on {first.get('side') or 'one side'} only", cut(re.sub(r"^Page\.\w+: ", "", said), 80)
    if of in ("page_error_live", "console_error_live"):
        return title, cut(said, 80)
    ref = str(first.get("ref") or "")
    return title, _address(ref, live) if first.get("kind") in ("request", "console") and ref.startswith("http") else ""


def outcome(report: dict[str, Any]) -> tuple[str, str]:
    """(what happened, the next fact about it or ''). The verdict word stands beside them."""
    if report.get("verdict") == "blocked":
        return _blocked(report)
    if report.get("verdict") == "incomplete":
        return _incomplete(report)
    findings = sorted_findings([f for f in report["findings"] if isinstance(f, dict)])
    if not findings:
        return "No differences found", _covered(report)
    config = report.get("config")
    what, detail = _finding(lead_finding(findings), str(config.get("live_url") or "") if isinstance(config, dict) else "")
    more = len(findings) - 1
    return what, " · ".join(p for p in (detail, f"{more} more finding{'' if more == 1 else 's'}" if more else "") if p)
