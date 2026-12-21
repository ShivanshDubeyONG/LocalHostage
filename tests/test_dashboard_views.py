"""Dashboard run views and the shareable summary download, on hand-made run folders.

Every value that must never leave the machine contains PLANTED, so one search of the download finds a leak.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from localhostage.capture import ConsoleRecord, RequestRecord
from localhostage.dashboard.run_lanes import lanes_for
from localhostage.dashboard.run_requests import group_rows, state_label
from localhostage.export_cmd import build_export
from localhostage.runner import Run, StepResult, save_run
from tests.test_dashboard import Dash, dash  # noqa: F401  (dash is a fixture)

PLANTED = "PLANTED"
LIVE_API = f"https://{PLANTED.lower()}-live.example/api?key={PLANTED}-KEY"


def side_run(side: str, variant: str) -> Run:
    base = "http://127.0.0.1:5173" if side == "local" else f"https://{PLANTED.lower()}-live.example"
    steps = [StepResult(0, "goto", {"value": "/"}, True, status=200, final_url=f"{base}/"),
             StepResult(1, "wait_for", {"value": "#answer"}, side == "local",
                        error="" if side == "local" else f"Timeout waiting for #answer {PLANTED}-ERROR")]
    if side == "local":
        steps.append(StepResult(2, "expect_text", {"selector": "#answer", "text": "ok"}, True))
    requests = [RequestRecord("GET", f"{base}/", "document", 200, 10.0, headers={"set-cookie": f"{PLANTED}-COOKIE"}),
                RequestRecord("GET", f"{base}/app.css", "stylesheet", 200, 3.0),
                RequestRecord("GET", f"{base}/api?key={PLANTED}-KEY", "fetch", 200 if side == "local" else 500, 20.0,
                              body_preview=f"{PLANTED}-BODY")]
    return Run(url=base, variant=variant, steps=steps, captures={"answer": f"{PLANTED}-CAPTURE"}, requests=requests,
               console=[ConsoleRecord("error", f"{PLANTED}-CONSOLE")] if side == "live" else [],
               page_errors=[f"{PLANTED}-PAGE-ERROR"] if side == "live" else [])


def write_run(runs: Path, name: str, verdict: str = "fail", status: str = "complete", retest: dict | None = None) -> Path:
    """A labelled fixture run: local passes all 3 steps, live gets a 500 from the API and fails step 2."""
    run_dir = runs / name
    variant = f"{PLANTED}-VARIANT"
    for side in ("local", "live"):
        (run_dir / variant / side).mkdir(parents=True)
        save_run(side_run(side, variant), run_dir / variant / side)
    report = {
        "created": "2026-01-01T10:00:00", "verdict": verdict, "status": status,
        "config": {"local_url": f"http://user:{PLANTED}-PASSWORD@127.0.0.1:5173", "live_url": LIVE_API, "flow": f"{PLANTED}.yaml"},
        "problems": [f"{PLANTED}-PROBLEM"] if status != "complete" else [],
        "scope": {"kind": "flow", "routes": [f"/{PLANTED}-ROUTE"], "interactions": 2, "variants": 1, "planned_steps": 3,
                  "summary": f"1 route checked {PLANTED}", "outside": f"{PLANTED}-OUTSIDE", "skipped": []},
        "checks": [{"name": "browser comparison", "state": "ran", "detail": f"{PLANTED}-DETAIL"},
                   {"name": f"{PLANTED}-CHECK", "state": "ran", "detail": "x"}],
        "findings": [
            {"check_id": "http_error_status", "severity": "high", "title": f"Live API returns 500 {PLANTED}-TITLE",
             "summary": f"token={PLANTED}-TOKEN", "suggested_fix": f"{PLANTED}-FIX",
             "evidence": [{"kind": "request", "side": "live", "status": 500, "ref": LIVE_API,
                           "detail": f"Authorization: Bearer {PLANTED}-BEARER"}]},
            {"check_id": f"{PLANTED}-CUSTOM-ID", "severity": "low", "title": "t", "summary": "s", "evidence": []},
        ],
        "runs": [{"variant": variant,
                  "local": {"ok": True, "steps": 3, "requests": 3, "console_messages": 0, "page_errors": 0},
                  "live": {"ok": False, "steps": 2, "requests": 3, "console_messages": 1, "page_errors": 1}}],
        "notes": f"{PLANTED}-NOTES",
    }
    (run_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (run_dir / "report.html").write_text(f"<html>{PLANTED}-REPORT</html>", encoding="utf-8")
    (run_dir / "replay.json").write_text(json.dumps({"secret": f"{PLANTED}-REPLAY"}), encoding="utf-8")
    if retest is not None:
        (run_dir / "retest.json").write_text(json.dumps(retest), encoding="utf-8")
    return run_dir


def test_summary_download_is_the_allowlisted_export_with_no_planted_values(dash: Dash, tmp_path: Path) -> None:
    run_dir = write_run(tmp_path / "runs", "20260101-100000")
    answer = dash.get("/runs/20260101-100000/summary.json")
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("application/json")
    assert answer.headers["content-disposition"] == 'attachment; filename="localhostage-summary-20260101-100000.json"'
    assert PLANTED not in answer.text and PLANTED.lower() not in answer.text
    data = answer.json()
    assert data == build_export(json.loads((run_dir / "report.json").read_text(encoding="utf-8")))
    assert data["verdict"] == "fail"
    assert [f["check_id"] for f in data["findings"]] == ["http_error_status", "unknown"]
    assert data["findings"][0]["http_statuses"] == [{"side": "live", "status": 500}]
    assert data["runs"][0]["live"] == {"ok": False, "steps": 2, "requests": 3, "console_messages": 1, "page_errors": 1}


def test_summary_route_never_serves_raw_run_files(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000")
    for path in ("report.json", "replay.json", "summary.json/../report.json", "PLANTED-VARIANT/live/run.json"):
        answer = dash.get(f"/runs/20260101-100000/{path}")
        assert answer.status_code == 404 or PLANTED not in answer.text, path
    assert dash.get("/runs/..%2Fsummary.json/summary.json").status_code == 404
    assert dash.get("/runs/20260109-100000/summary.json").status_code == 404


def test_run_without_a_known_verdict_has_no_summary_link_and_the_route_refuses(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000", verdict="maybe")
    page = dash.get("/runs/20260101-100000/overview").text
    assert "Download shareable summary" not in page and "Private evidence" in page
    answer = dash.get("/runs/20260101-100000/summary.json")
    assert answer.status_code == 422 and "no known verdict" in answer.text


def test_overview_leads_with_verdict_strongest_next_action_and_one_comparison(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000")
    page = dash.get("/runs/20260101-100000/overview").text
    order = [page.index(s) for s in ('class="verdict verdict-fail"', "Strongest difference", 'id="h-next"', 'class="lane-rows"', "Other findings (1)")]
    assert order == sorted(order)
    assert 'href="/runs/20260101-100000/summary.json" download>Download shareable summary' in page
    assert 'href="/runs/20260101-100000/report.html">Full report</a> <span class="private-tag">Private evidence' in page
    assert page.count('class="lane-rows"') == 1 and "<table" not in page  # the lines are the only comparison on Overview
    assert 'data-side="live" data-state="failed"' in page and 'href="steps#step-PLANTED-VARIANT-live-1"' in page
    assert 'data-side="live" data-state="unreached"' in page  # live never reached step 3
    assert 'href="requests">3 requests</a>' in page and 'href="requests#req-PLANTED-VARIANT-2"' in page
    assert 'href="steps#console-PLANTED-VARIANT-live">2 browser errors</a>' in page
    assert "<script" not in page


def test_blocked_and_incomplete_runs_never_look_like_a_pass(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000", verdict="blocked", status="blocked")
    write_run(tmp_path / "runs", "20260102-100000", verdict="incomplete", status="incomplete")
    write_run(tmp_path / "runs", "20260103-100000", verdict="pass")
    blocked = dash.get("/runs/20260101-100000/overview").text
    incomplete = dash.get("/runs/20260102-100000/overview").text
    passed = dash.get("/runs/20260103-100000/overview").text
    assert 'run-head run-state-blocked' in blocked and "Not a pass<" in blocked
    assert 'run-head run-state-incomplete' in incomplete and "Not a pass<" in incomplete
    assert "Why this run is blocked" in blocked and "Why this run is incomplete" in incomplete
    assert 'run-head run-state-pass' in passed and "Not a pass" not in passed
    assert "Not compared, so no step" in blocked and "Not compared, so no step" not in incomplete


def test_requests_tab_lists_flagged_rows_first(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000")
    page = dash.get("/runs/20260101-100000/requests").text
    assert "Flagged or failed (1)" in page and "Matched (2)" in page and "Only on one side" not in page
    flagged, matched = page.split("Matched (2)")
    assert 'id="req-PLANTED-VARIANT-2"' in flagged and "/api?key=" in flagged
    assert "/app.css" in matched and "/api?key=" not in matched
    assert '<span class="tab-count">1<span class="vh"> to look at</span></span>' in page


def test_steps_tab_puts_failed_steps_and_errors_before_every_step(dash: Dash, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20260101-100000")
    page = dash.get("/runs/20260101-100000/steps").text
    failed, errors, every = page.index("Failed steps (1)"), page.index("Console and page errors"), page.index("Every step")
    assert failed < errors < every
    assert 'href="#step-PLANTED-VARIANT-live-1"' in page and 'id="step-PLANTED-VARIANT-live-1"' in page
    assert 'id="console-PLANTED-VARIANT-live"' in page and "PLANTED-PAGE-ERROR" in page


def test_retest_tab_keeps_all_four_groups_in_a_fixed_order(dash: Dash, tmp_path: Path) -> None:
    item = {"check_id": "document_http_error", "severity": "high", "title": "Live 500"}
    diff = {"fixed": [item], "new": [], "still present": [item], "not verified": [{**item, "reason": "an earlier step failed"}]}
    write_run(tmp_path / "runs", "20260101-100000")
    write_run(tmp_path / "runs", "20260102-100000", retest={"compared_to": "20260101-100000", "diff": diff})
    page = dash.get("/runs/20260102-100000/retest").text
    heads = [page.index(h) for h in ("Still present (1)", "Not verified (1)", "Fixed (1)")]
    assert heads == sorted(heads) and "New (0)" not in page
    assert re.findall(r'diff-chip [^>]*>([A-Za-z ]+) <strong>(\d)', page) == [("Still present", "1"), ("New", "0"), ("Not verified", "1"), ("Fixed", "1")]
    assert "Why: an earlier step failed" in page and 'href="/runs/20260101-100000/overview"' in page
    plain = dash.get("/runs/20260101-100000/retest").text
    assert "Compared with" not in plain and "Retest this run" in plain


def test_failed_rows_are_split_from_the_matched_ones() -> None:
    runs = {s: side_run(s, "v") for s in ("local", "live")}
    rows = [{"local": a, "live": b, "state": "same", "cited": [], "anchor": f"r{i}"}
            for i, (a, b) in enumerate(zip(runs["local"].requests, runs["live"].requests))]
    groups = {name: [r["anchor"] for r in found] for name, found in group_rows(rows).items()}
    assert groups == {"flagged": ["r2"], "one_side": [], "matched": ["r0", "r1"]}


def test_a_request_only_one_side_made_is_flagged_only_when_it_failed_or_is_cited() -> None:
    def row(name: str, state: str, local: int | None, live: int | None) -> dict:
        made = {s: RequestRecord("GET", f"http://{s}/{name}", "fetch", code, 1.0, "") if code else None
                for s, code in (("local", local), ("live", live))}
        return {**made, "state": state, "cited": [], "anchor": name}
    rows = [row("quiet", "one-side", 200, None), row("broken", "one-side", None, 500), row("both-404", "same", 404, 404),
            row("cited", "cited", None, 200), row("diff", "differs", 200, 500), row("ok", "same", 200, 200)]
    groups = {name: [r["anchor"] for r in found] for name, found in group_rows(rows).items()}
    assert groups == {"flagged": ["cited", "diff", "broken", "both-404"], "one_side": ["quiet"], "matched": ["ok"]}
    assert [state_label(r) for r in rows] == ["Local only", "Failed, live only", "Failed on both", "Cited by a finding", "Failed on live", "Matched"]


def test_live_line_turns_away_at_the_cited_row_and_nowhere_else() -> None:
    variant = {"name": "v", "runs": {s: side_run(s, "v") for s in ("local", "live")}}

    def paths(evidence: list[dict] | None) -> list[str]:
        findings = [{"severity": "high", "evidence": evidence}] if evidence is not None else []
        lanes = lanes_for(variant, findings, "v", lambda v, s, i: f"{v}-{s}-{i}", None)
        return [r["path"] for r in lanes["rows"]] + [lanes["browser_path"]]

    assert paths(None) == ["together"] * 4  # live failed step 2, but no finding says it differs
    assert paths([{"step_index": 1}]) == ["together", "turns", "apart", "apart"]
    assert paths([{"kind": "console"}]) == ["together", "together", "together", "turns"]  # belongs to no step: the Page row
