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
- [x] P4-T5 — Gallery
  - Add fixture apps: `wrong_host`, `localhost_baked`, `same_answer`, `cors_missing`, `http_500`, `undefined_url`. `tests/test_gallery.py` is parametrised: each broken app must produce its expected `check_id`; `good` must produce no medium/high finding. It prints a "detected N of N" summary.
  - Done when: the gallery test passes. If a check cannot be made to fire for its app, mark PARTIAL and say which; do not weaken the assertion.

## Phase 5 — CLI end to end
- [x] P5-T1 — `check` command
  - Runs scan, `run_pair`, checks; writes `runs/<timestamp>/report.json` (config echo, findings, runs summary) and prints a readable summary. Exit codes per PROJECT.md.
  - Done when: CLI test against `good` exits 0 and against `wrong_host` exits 1, and both leave a valid `report.json`.
- [x] P5-T2 — `retest` and `history`
  - `retest [run-dir]` reruns with the config stored in that run's `report.json` (default: latest run) and prints a diff by `check_id` + key evidence: fixed / still present / new. `history` lists runs with date, verdict, finding counts.
  - Done when: test simulates a fix (switch the fixture from broken to good between two runs) and sees the finding reported as fixed.

## Phase 6 — Basic frontend (STOP after this phase)
- [x] P6-T1 — HTML report
  - `report.py` + `templates/report.html.j2` + `static/base.css`: one self-contained `report.html` per run: header (URLs, time, verdict), findings list (severity badge, title, summary, suggested fix, evidence inside `<details>`), local-vs-live request table per variant, relative screenshot images, and the retest diff section when present. Plain semantic HTML; CSS custom properties and class names documented in a comment at the top of `base.css` so the author can restyle. No JS framework.
  - Done when: tests render a report from a fixture run and assert key content; open the file in headless Chromium (screenshot saved to `runs/`) and confirm it renders with no console errors.
- [x] P6-T2 — Runs index and `serve`
  - Generate `runs/index.html` listing all runs (newest first, verdict, finding counts, link to each report). `localhostage serve [--port]` serves `runs/` on localhost using the standard library. `check` and `retest` regenerate the index.
  - Done when: test starts the server, fetches the index and a report with httpx, both return 200 with expected text.
- [x] P6-T3 — README and final check
  - Write an honest README: what it does, install, quick start with the example config and flow, the command list, the gallery (state plainly that the author wrote it, so it is a regression suite, not an independent benchmark), and a "Known limits / future work" section (stale build, cold start, cookies, auth flows, recorder, CI). Do not claim anything not built. Run every command shown in the README and fix the README if any fails.
  - Done when: full `python -m pytest -q` passes and every README command was run once with real output checked.

## Phase 7 — Harden and make it demo-able
- [x] P7-T1 — Full-suite health
  - Run the whole test suite. Fix every failing, flaky or unexplained-skipped test by fixing the code, never by weakening the test. Remove stray files that do not belong in the repo (for example scratch files). Make sure runs/ and .loop/ are gitignored and `git status` is clean after tests run.
  - Done when: `python -m pytest -q` shows 0 failures and no unexplained skips, and `git status --short` is empty afterwards.
- [x] P7-T2 — End-to-end CLI tests on the gallery
  - Add `src/localhostage/__main__.py` so `python -m localhostage` works. Write `tests/test_e2e_cli.py` that runs the real CLI in a subprocess against every gallery app (temp config and flow files) and asserts the exit code and the expected check_id in report.json; the good app must exit 0. Fix any bug this finds in the tool.
  - Done when: the e2e test passes for every gallery app and for the good app.
- [x] P7-T3 — `demo` command
  - Move or copy the gallery fixture apps into the package (for example `src/localhostage/demo_apps/`) so they ship with it, and make the tests use that location. Add `localhostage demo [--broken NAME|none]`: starts the good app as "local" and the chosen broken app (default wrong_host) as "live", runs the full check, writes the report, prints the report path and the findings summary. Exit codes as in `check`.
  - Done when: tests show `demo` exits 1 with a finding and creates report.html, and `demo --broken none` exits 0; run both for real and show the output in your report.
- [x] P7-T4 — Report usability pass (still basic, no heavy styling)
  - In report.html and the runs index: clear verdict banner, findings sorted by severity, readable evidence with long URLs and bodies wrapped, a friendly "No problems found" empty state, a proper title and lang attribute, and a layout that works at 400px wide with no horizontal overflow. Keep the documented class names and CSS variables stable.
  - Done when: a Playwright test renders reports for a broken run and a clean run at 1280px and 400px, asserts no console errors and `document.documentElement.scrollWidth <= window.innerWidth`, and saves screenshots under runs/.
- [x] P7-T5 — Graceful failures
  - The CLI must never show a raw traceback for user mistakes: unreachable live URL, timeout, non-HTML response, missing config or flow file, a selector that is not found, redirects. Each gives a plain message naming what to fix and exit code 2 (or a finding where it is a real result). Add a `--timeout` option to `check` and `scan`.
  - Done when: tests cover each case above.
- [x] P7-T6 — `init` command
  - `localhostage init` writes an example localhostage.yaml and flows/example.flow.yaml into the current folder, refusing to overwrite existing files, and prints the next steps.
  - Done when: tests cover creating files and refusing to overwrite.
- [x] P7-T7 — README truth pass
  - Update the README for demo, init, check, retest, history, serve, and the gallery caveat (author-written, a regression suite). Keep "Known limits / future work" accurate. Run every command shown in the README and fix the README or the code if any fails.
  - Done when: every README command was run once with real output checked and the full test suite passes.
- [x] P7-T8 — Fresh-copy verification
  - Use Python (shutil) to copy the project into a folder named `.fvcopy` at the repo root, excluding venv, .venv, .fv, .fvcopy, .git, runs, .loop, __pycache__. Create a fresh venv at `.fv` (python -m venv .fv). Run these from the repo root using the venv's python by relative path (do not chain commands with && or ;): `.fv/Scripts/python -m pip install -e ".fvcopy[dev]"`, then `.fv/Scripts/python -m pytest -q .fvcopy/tests`, then `.fv/Scripts/localhostage demo` and `.fv/Scripts/localhostage demo --broken none`. When finished, remove .fv and .fvcopy with Python shutil.rmtree. Append a "FRESH COPY CHECK" section to PROGRESS.md with exact results.
  - Done when: in the fresh copy the full suite passes and both demo commands behave as in P7-T3, or the exact failure is recorded as BLOCKED with the reason.
- [x] P7-T9 — Fix the flaky 400px test
  - The clean-report test at 400px width is flaky. Reproduce it by running that test at least 15 times in a Python loop (subprocess). Find the real cause (for example measuring layout before fonts, images or styles have settled) and fix it with a proper wait on a real condition, not by adding a blind sleep or loosening the assertion. Then prove it.
  - Done when: that test passes 20 times in a row, and the full suite still passes.
- [x] P7-T10 — retest on demo runs
  - `retest` on a run made by `demo` currently exits 2 because the demo servers are gone. Make `demo` store in report.json that it was a demo run and which broken app it used, and make `retest` on such a run re-run the same demo and print the fixed / still present / new diff. Keep the normal retest path unchanged. Update the README text for this.
  - Done when: tests cover retest after `demo --broken wrong_host` (finding still present) and show the normal fixed case still works; run both for real and show the output in your report.
- [x] P7-T11 — Final genuine audit
  - Do not assume anything passes; run it and read the output. Check: (1) full test suite passes twice in a row; (2) every CLI command has useful `--help` text; (3) in a temp folder, `localhostage init` then a real `check` against a locally started fixture pair works end to end; (4) `serve` serves the runs index and a report (fetch both with httpx); (5) every command in the README works; (6) repo hygiene: no scratch or stray files, no secrets, `git status` clean after tests, .gitignore sane, pyproject has name, version, description and python requirement; (7) no Co-Authored-By trailer and no AI attribution in any `git log` message, in README.md, or in source file headers under src/ and tests/. The loop tooling is expected to mention Claude and must not be edited by this task: CLAUDE.md, run_loop.py, prompts/, SETUP.md, PLAN.md, PROGRESS.md and .gitignore; (8) `python -m pip check` is clean. Fix real problems you find (small fixes only, each with a test where it makes sense). Append a "FINAL CHECK" section to PROGRESS.md: what works, what was fixed in this task, and the honest weak points that remain.
  - Done when: items 1 to 8 pass or any remaining issue is listed honestly in the FINAL CHECK section, and the full suite passes.

## Phase 8 — Post-deploy workflow
Generated runs, exports, wheels and smoke-test venvs go under runs/, build/, dist/, a pytest tmp_path or another gitignored folder; never commit them. Do not run checks against StayGrid, Indexora or any other real deployment in this phase; use the built-in demo apps and test fixtures.
- [x] P8-T1 — Export a shareable run summary
  - Add `localhostage export RUN_DIR --format json`. Build the versioned JSON from an allowlist: verdict, numeric coverage, known check IDs and severities, check execution states, and typed HTTP statuses or error counts where available. Preserve blocked and incomplete verdicts. Exclude arbitrary text, URLs, headers, inputs, bodies, console messages, paths, request IDs, screenshots, and replay data. Leave existing private reports and retest unchanged. Export exit 0 means serialization succeeded.
  - Done when: CLI tests cover pass, fail, blocked, incomplete and legacy reports, and planted secrets in every excluded field are absent from stdout.
- [x] P8-T2 — Add CI output to a real check
  - Add `check --ci` using the same summary serializer and comparison engine. It must work with Quick Check and saved flows. Emit one JSON object to stdout, with safe diagnostics and no raw evidence in CI output. Keep exit 0 for the existing successful check outcome, 1 for findings that fail the check, and 2 for a blocked, incomplete, or invalid run. Keep normal CLI output unchanged. A redirect to a generic 200 page or missing result must not satisfy a saved assertion.
  - Done when: CLI tests exercise all three exit codes, validate stdout as JSON, check that deliberately planted secrets do not appear in stdout or stderr, and cover a saved-flow assertion failure.
- [x] P8-T3 — Provide an adoptable post-deploy workflow
  - Add a copyable GitHub Actions example and concise documentation for an app owner. Start with workflow_dispatch and one meaningful public route or saved assertion. Explain how to trigger it after a confirmed successful deploy once the owner wires in their deployment system. Show a baseline started inside the runner or an already reachable comparison target. Explain that a hosted runner cannot reach the developer's laptop localhost. Preserve the check exit code when saving or uploading the summary, including on failure. Upload only the allowlisted JSON. Do not add a provider-specific hook without verified provider behavior and authorization. Do not wire this into StayGrid, Indexora, or any other deployment tonight.
  - Done when: an automated fixture-based test exercises the documented invocation for both success and failure and demonstrates that artifact handling does not turn exit 1 or 2 into success.
- [x] P8-T4 — Verify the installed post-deploy workflow
  - Extend the installed-wheel smoke test to exercise the new CI path from outside the source checkout. Keep existing wheel and pytest workflows. Update README with the exact commands, the output and exit-code contract, the distinction between shareable JSON and private reports, and the verified limits. Keep the actual post-deploy trial on an owned app as a pending acceptance item until it happens.
  - Done when: the full pytest suite, a fresh local wheel install smoke test, and git diff --check pass. A fixture run is integration coverage, not a real post-deploy case study.

## Phase 9 — Live startup retry evidence
Goal: tell a persistent live failure apart from a page that recovered on one retry, without claiming to diagnose a cold start. Verify against local fixtures only. Do not call StayGrid, Indexora or any other real deployment, and leave the Indexora workflow, saved flows and normal Quick Check runs unchanged. Generated runs, wheels and smoke-test venvs go under runs/, build/, dist/, a pytest tmp_path or another gitignored folder; never commit them.
- [x] P9-T1 — Capture an opt-in live startup retry
  Add an explicit Quick Check flag such as `--retry-live-once`. With the flag off, keep current behavior. With it on, if the first live navigation times out or receives 502, 503, or 504, wait a short bounded delay and retry that one public navigation once. Do not rerun localhost, replay a saved interaction, or retry HTTP 429, ordinary HTTP 500, or a wrong result. Preserve both attempts and their observed outcomes separately. Give the browser its first attempt before a supplemental live scan can warm the target. Do not overwrite the original evidence or add an invisible preflight.
  Done when: deterministic tests prove no retry by default, no retry for 429/500, exactly one retry for eligible failures, and preservation of the first failure for both a recovery and a persistent failure.

- [x] P9-T2 — Explain startup recovery in reports and replay
  Show the two attempt outcomes and observed timing in CLI output, the dashboard, and the standalone report. Use "Recovered on retry" only if the second navigation actually succeeds. Use "Failed again" when it does not. Do not label either result a cold start. Keep the original failure or blocked exit code even if the retry recovers. Persist the opt-in setting in replay data for new Quick Checks, and preserve compatibility with older runs. If attempt data appears in the shareable JSON, limit it to validated status codes, numeric timings, and fixed enum values. Never include raw URLs, exception text, or screenshots there.
  Done when: end-to-end tests verify the verdict, exit code, displayed evidence, replay behavior, older-run compatibility, and safe CI JSON output.

- [x] P9-T3 — Verify the installed startup check and document its limits
  Run the new option using the installed wheel from outside the checkout. Document exactly when it retries, what recovery means, how timing is measured, and why recovery leaves the first failure visible. Include a small reproducible example. Keep saved flows, normal Quick Check runs, and the existing Indexora workflow unchanged.
  Done when: targeted tests, full pytest, the fresh installed-wheel smoke check, and git diff --check pass. Report what the fixture verification proves and leave real deploy validation pending.

## Phase 10 — Final frontend pass
Goal: give the dashboard and offline report the visual quality of the author's SecondLook frontend, translated into a deployment debugging tool. Read docs/development/design-reference.md first: it records the SecondLook layout, token and graphic principles (source commit 0122221) because the loop cannot read outside this repo. Read the current templates, CSS, view models and tests before changing them. Do not edit SecondLook, change CLI behavior, publish a release or touch any deployment. Verify with labeled local fixtures and the built-in demo apps only; never call StayGrid, Indexora or any other live app. QA screenshots, generated runs, wheels and smoke-test venvs go under runs/, build/, dist/, a pytest tmp_path or another gitignored folder; never commit them.
- [ ] P10-T1 — Rebuild New Check as an editorial workbench
  Use SecondLook's split-poster composition: one strong headline and the usable check form on the left, an original framed local/live illustration on the right. Keep Local URL, Live URL, Route, Timeout, and Run comparison immediately accessible. Stack the form first on mobile. Put saved flows and recent real runs below; keep the demo gallery separate. Define a coherent visual system: warm paper and ink, a deep mineral-blue accent, strong display typography, precise monospace evidence, thin rules, and restrained status colors. Use system fonts and authored CSS or inline SVG. Label any schematic as illustrative; it must never look like a run result.
  Done when: browser tests verify a real fixture submission works, keyboard focus is visible, and the form stays usable without horizontal overflow at 390px and 1280px. Capture fixture-only desktop and mobile QA screenshots outside Git.

- [ ] P10-T2 — Make the first divergence the report's signature screen
  Give Run Overview one dominant verdict and scope statement. Build a prominent two-lane comparison from actual recorded steps. Align corresponding local/live steps; make the first supported difference visually obvious and link it to the exact request or step. Mark skipped, unreached, or unavailable evidence clearly. Show the selected evidence and next debugging action in an adjacent panel or accessible disclosure. Use ordinal steps unless real timing data supports a timeline. Surface both startup attempts on a recovered retry, with its original failure verdict intact. Use the Indexora case as the design test: HTTP 200 on both sides can coexist with a live browser crash. Do not hardcode that headline into other reports.
  Done when: browser tests cover a live-only failure, a scoped pass, blocked/incomplete runs, and recovery on retry. The visual evidence must agree with the actual run data and the links must land on the right records.

- [ ] P10-T3 — Carry the design through the dashboard and offline report
  Redesign Requests, Steps & Console, Retest, History, and Demo Gallery with the same typography, rules, spacing, and compact navigation. Keep the run tabs visible early on narrow screens. Put relevant errors and failed actions first. Keep the shareable summary easy to find and full reports labeled private. Preserve the standalone report's offline behavior and carry over the visual hierarchy where appropriate. Keep the current script-free contract. Add subtle CSS motion only where it helps reveal the comparison or selection, and respect reduced motion.
  Done when: browser tests verify deep links, tab navigation, keyboard access, mobile layout, existing retest categories, and safe summary export. Open the standalone report offline and verify it still renders and exposes its evidence.

- [ ] P10-T4 — Verify the finished frontend and prepare the release notes
  Review actual browser screenshots of New Check and fail, pass, blocked, incomplete, and retry states. Fix clipped headings, sprawling whitespace, hidden actions, and visually ambiguous statuses. Keep the letterforms and main graphics consistent across screens. Remove stale README wording that says the P9 installed-wheel checks have never run on Linux/GitHub; link successful run 50813881935 and keep real-deploy retry validation listed as pending. Update only affected README screenshots if verified safe fixture captures add value. Do not change CLI behavior or claim a release was published.
  Done when: targeted browser tests, full pytest, a fresh installed-wheel smoke test, and git diff --check pass. Confirm assets are packaged, the dashboard starts from the installed wheel, and private reports/screenshots were not staged.

## STOP HERE
The loop is finished after Phase 10. Real deploy validation of the startup retry is still pending; so is the real post-deploy trial wired to a deploy hook.
