# PLAN.md — task list

Rules: one task per run. Tick `[x]` only when the "Done when" line is true and you have seen it pass. The loop pauses at the end of every phase so the author can review.

## Phase 0 — Skeleton
- [x] P0-T1 — Project skeleton
  - Create `pyproject.toml` (src layout, package `localhostage`, console script `localhostage`, deps: playwright, httpx, pyyaml, jinja2; optional dev dep: pytest), `src/localhostage/__init__.py` with `__version__`, `src/localhostage/cli.py` (argparse, `--version`), `tests/test_smoke.py`, `.gitignore` (venv, __pycache__, runs/, .loop/, *.egg-info), and a short honest `README.md` stub (name, one-line purpose, "work in progress").
  - Done when: `pip install -e ".[dev]"` succeeds, `localhostage --version` prints the version, `python -m pytest -q` passes.
- [x] P0-T2 — Browser works
  - Document `python -m playwright install chromium` in README. Add `tests/test_browser.py` (marked `browser`, marker registered in pyproject) that launches headless Chromium, loads a `data:` URL, and reads the page title.
  - Done when: the browser test passes. If Chromium cannot be installed here, mark BLOCKED and say exactly why.

## Phase 1 — Models, config, flow
- [x] P1-T1 — Models
  - `models.py`: `Severity`, `Confidence` (str enums), `Evidence`, `Finding` dataclasses with `to_dict()` and a severity sort key. Fields as in PROJECT.md.
  - Done when: tests cover construction, `to_dict`, and sorting high before low.
- [x] P1-T2 — Config loader
  - `config.py` loads and validates `localhostage.yaml` per PROJECT.md. Missing or wrong-typed fields raise a clear `ConfigError` that names the field. Add `localhostage.example.yaml`. Implement the `live_is_remote` auto-detect (non-loopback host means remote).
  - Done when: tests cover a valid file, each missing required field, a bad type, and the remote detection.
- [x] P1-T3 — Flow parser
  - `flow.py` parses flow YAML: steps `goto`, `fill`, `click`, `wait_for`, `capture`; `variants` with `${name}` substitution. Unknown step names raise a clear error. Add `flows/example.flow.yaml`.
  - Done when: tests cover parsing, substitution, no-variants case, and unknown step error.

## Phase 2 — Fixture apps and static scanner
- [x] P2-T1 — Fixture harness and `good` app
  - `tests/fixtures/`: a helper that starts a tiny frontend server and a tiny API server (stdlib `http.server` in threads, random free ports) and returns their URLs as a context manager. `good` app: page with `#q`, `#ask`, `#answer`; `app.js` with the API base URL baked in as a string; API `/answer?q=` returns JSON whose answer depends on `q` and sends CORS headers.
  - Done when: a test starts `good`, fetches the page and the API with httpx, and gets different answers for two different `q` values.
- [x] P2-T2 — Scanner
  - `scanner.py`: fetch the page with httpx, find `<script src>` files, download each, return a `ScanResult` listing bundle files, any `localhost`/`127.0.0.1` references (with a short snippet), and the distinct absolute http(s) URLs found.
  - Done when: tests run it against the `good` fixture and a synthetic page with a baked `localhost` URL.
- [x] P2-T3 — Scanner findings
  - `scan_to_findings(scan, live_is_remote, expected_api_host)` returns findings `localhost_in_bundle` and `unexpected_api_host` per PROJECT.md, each with evidence and a suggested fix (plain text, mentions checking the production env var and rebuilding).
  - Done when: tests cover fires / does not fire for both checks, including `expected_api_host` unset.
- [x] P2-T4 — `scan` command
  - `localhostage scan [--config path]` prints findings as readable text and exits 1 on any medium/high finding, 0 otherwise, 2 on tool error (bad config, unreachable URL).
  - Done when: a CLI test runs it against fixtures and checks output and exit code.

## Phase 3 — Flow runner
- [x] P3-T1 — Basic runner
  - `runner.py`: `run_flow(url, flow, variant, out_dir)` using Playwright sync API; executes the steps and returns a `Run` with step results and captured outputs. Verify every Playwright call against the installed version first.
  - Done when: browser test runs the example flow against `good` and captures a non-empty answer for each variant.
- [x] P3-T2 — Capture network, console, screenshots
  - Record each request (method, url, resource type, status, duration, failure), selected response headers, JSON body preview (2 KB max, fetch/xhr only), console messages (type + text), page errors, and a final screenshot (plus one on failure). Save `run.json` and screenshots in the run directory.
  - Done when: browser test shows `good` run has the API request with status 200 and its body preview, and `run.json` loads back into a `Run`.
- [x] P3-T3 — Run both targets
  - `run_pair(config, flow)` runs every variant on local and on live and returns a `RunPair`. A failing step is recorded in the run, not raised.
  - Done when: browser test with `good` as both sides returns matching pairs; another test with a missing selector records the failure without crashing.

## Phase 4 — Comparison and checks
- [x] P4-T1 — Normalisation and helpers
  - `compare.py`: mask volatile text (default masks for UUIDs, ISO timestamps, plus config masks), host extraction (host and host:port), pairing requests by method+path ignoring host.
  - Done when: unit tests cover each mask, host extraction, and pairing with differing hosts.
- [x] P4-T2 — Network checks
  - `wrong_api_host`, `undefined_in_url`, `http_error_status`, `request_failed`, `mixed_content`, `cors_blocked`, `slow_response` in `checks/network.py`. For `cors_blocked`, first trigger a real CORS failure in Chromium with a fixture and record exactly what Playwright reports; write the check against that real output.
  - Done when: each check has a unit test on synthetic runs (fires and does not fire), and `cors_blocked` has a browser test against a real blocked request. In the report, state the real console wording you observed.
- [x] P4-T3 — Behaviour checks
  - `same_output_for_different_inputs`, `fallback_signal`, `output_differs_from_local` in `checks/behaviour.py`, using the masks from P4-T1.
  - Done when: unit tests cover fires / does not fire for each, including a single-variant flow (same-output check is skipped, not an error).
- [x] P4-T4 — Registry
  - `checks/__init__.py`: `run_checks(pair, scan, config)` runs every check, isolates exceptions (a crashing check becomes an `info` finding named `check_crashed`), returns findings sorted by severity then confidence.
  - Done when: tests cover ordering and crash isolation.
- [ ] P4-T5 — Gallery
  - Add fixture apps: `wrong_host`, `localhost_baked`, `same_answer`, `cors_missing`, `http_500`, `undefined_url`. `tests/test_gallery.py` is parametrised: each broken app must produce its expected `check_id`; `good` must produce no medium/high finding. It prints a "detected N of N" summary.
  - Done when: the gallery test passes. If a check cannot be made to fire for its app, mark PARTIAL and say which; do not weaken the assertion.

## Phase 5 — CLI end to end
- [ ] P5-T1 — `check` command
  - Runs scan, `run_pair`, checks; writes `runs/<timestamp>/report.json` (config echo, findings, runs summary) and prints a readable summary. Exit codes per PROJECT.md.
  - Done when: CLI test against `good` exits 0 and against `wrong_host` exits 1, and both leave a valid `report.json`.
- [ ] P5-T2 — `retest` and `history`
  - `retest [run-dir]` reruns with the config stored in that run's `report.json` (default: latest run) and prints a diff by `check_id` + key evidence: fixed / still present / new. `history` lists runs with date, verdict, finding counts.
  - Done when: test simulates a fix (switch the fixture from broken to good between two runs) and sees the finding reported as fixed.

## Phase 6 — Basic frontend (STOP after this phase)
- [ ] P6-T1 — HTML report
  - `report.py` + `templates/report.html.j2` + `static/base.css`: one self-contained `report.html` per run: header (URLs, time, verdict), findings list (severity badge, title, summary, suggested fix, evidence inside `<details>`), local-vs-live request table per variant, relative screenshot images, and the retest diff section when present. Plain semantic HTML; CSS custom properties and class names documented in a comment at the top of `base.css` so the author can restyle. No JS framework.
  - Done when: tests render a report from a fixture run and assert key content; open the file in headless Chromium (screenshot saved to `runs/`) and confirm it renders with no console errors.
- [ ] P6-T2 — Runs index and `serve`
  - Generate `runs/index.html` listing all runs (newest first, verdict, finding counts, link to each report). `localhostage serve [--port]` serves `runs/` on localhost using the standard library. `check` and `retest` regenerate the index.
  - Done when: test starts the server, fetches the index and a report with httpx, both return 200 with expected text.
- [ ] P6-T3 — README and final check
  - Write an honest README: what it does, install, quick start with the example config and flow, the command list, the gallery (state plainly that the author wrote it, so it is a regression suite, not an independent benchmark), and a "Known limits / future work" section (stale build, cold start, cookies, auth flows, recorder, CI). Do not claim anything not built. Run every command shown in the README and fix the README if any fails.
  - Done when: full `python -m pytest -q` passes and every README command was run once with real output checked.

## STOP HERE
The loop is finished. The author designs the frontend, tries the tool on SecondLook, and writes the final story. Do not add more tasks.
