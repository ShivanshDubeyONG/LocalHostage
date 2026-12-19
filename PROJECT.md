# LocalHostage — project spec

Name: your app is being held hostage by localhost. LocalHostage finds out why the live link behaves differently, and proves when you have freed it.

> "My app works on localhost. Show me why the live link behaves differently, and verify the fix."

## What it is
A local command-line tool (with a static HTML report) for developers. You give it:
- your localhost URL and your deployed URL
- one user flow described in a YAML file (open page, type something, click, read the result)
- optionally, which backend the live frontend is supposed to talk to

It runs the same flow against both URLs with a real browser (Playwright), records what happened (network requests, console errors, screenshots, the visible result), and runs a list of named checks. Each check that fires produces a finding with evidence and a suggested next step. After you fix and redeploy, `retest` runs the same flow again and says which findings are fixed, still present, or new.

## The origin story (use it in the README, honestly)
The author's SecondLook project (Vite frontend + FastAPI backend) worked locally. The deployed site loaded and accepted questions, but every question returned the same answer. There were several possible causes (wrong backend URL, old backend code, fallback mode) and no fast way to tell. LocalHostage is the tool he wished he had.
Do NOT claim the root cause of the SecondLook bug was ever established. It was not.

## What it can honestly claim
- It reports observed differences, with evidence (request URL, status, console text, screenshot).
- It gives a "likely cause" with a confidence level. It never claims a certain root cause.
- It cannot know the app is in "fallback mode" unless the app exposes a signal (a header or a JSON field) and the user configures it.

## Non-goals (v1)
Login/auth flows, multi-page journeys, frameworks other than "any web app reachable by a browser", cloud accounts, paid APIs, LLM calls, a flow recorder, CI integration.

## Tech
Python 3.11+, Playwright (sync API, Chromium), httpx, PyYAML, Jinja2, pytest. CLI with argparse. Report = one static HTML file plus JSON.

## Repository layout (target)
```
localhostage/
  pyproject.toml
  README.md
  localhostage.example.yaml
  flows/example.flow.yaml
  src/localhostage/
    __init__.py
    cli.py          # argparse commands
    config.py       # load + validate localhostage.yaml
    flow.py         # parse flow YAML
    models.py       # Finding, Evidence, Severity, Confidence
    scanner.py      # static scan of live HTML + JS bundles
    runner.py       # Playwright flow runner, captures a Run
    compare.py      # normalisation + pairing of local/live runs
    checks/         # one module per group of checks, plus registry
    report.py       # report.json + report.html
    templates/report.html.j2
    static/base.css
  tests/
    fixtures/       # tiny broken apps (the "gallery")
    test_*.py
  runs/             # output of each check run (gitignored)
```

## Config file (`localhostage.yaml`)
```yaml
local_url: http://localhost:5173
live_url: https://my-app.example.com
expected_api_host: api-v2.example.com   # host (or host:port) the LIVE frontend should call
flow: flows/ask-question.flow.yaml
live_is_remote: null        # null = detect (non-loopback host means remote)
slow_ms: 5000               # live API calls slower than this get flagged
masks:                      # extra regexes blanked out before comparing text
  - "\\d{4}-\\d{2}-\\d{2}T[\\d:.]+Z"
fallback_signal:            # optional; only if the app exposes one
  header: x-fallback        # or: json_field: mode
  value: "true"
```

## Flow file
```yaml
name: ask a question
steps:
  - goto: /
  - fill: {selector: "#q", value: "${q}"}
  - click: "#ask"
  - wait_for: "#answer"
  - capture: {name: answer, selector: "#answer"}
variants:                    # same flow, different inputs (used by the same-output check)
  - {name: a, values: {q: "What is the capital of France?"}}
  - {name: b, values: {q: "How do magnets work?"}}
```
`capture` marks the element whose text is the "result" of the flow. `${name}` is replaced from the variant's values. A flow with no variants runs once.

## Data model
- `Run`: url, variant name, step results, captured outputs, requests, console messages, page errors, screenshot paths, started/finished time.
- `Request`: method, url, resource_type, status, duration_ms, failure (if any), response header names/values (selected), body preview (first 2 KB, API calls only).
- `Finding`: check_id, title, severity (high/medium/low/info), confidence (high/medium/low), summary, evidence list, suggested_fix.
- `Evidence`: kind (request/console/bundle/screenshot/output), detail, side (local/live), ref (url or file path).

## Checks (v1) and how each one detects
| check_id | fires when | evidence |
|---|---|---|
| localhost_in_bundle | live JS bundle contains localhost/127.0.0.1 and live is remote | file + snippet |
| unexpected_api_host | absolute URLs in bundle never include `expected_api_host` | list of hosts found |
| wrong_api_host | live fetch/xhr request goes to a host other than `expected_api_host` | request URL + status |
| undefined_in_url | a live request URL has an `undefined`/`null`/`[object Object]` path part | request URL |
| http_error_status | live fetch/xhr is 4xx/5xx where the local one succeeded | both requests |
| request_failed | live request failed at network level | failure text |
| mixed_content | live page is https and requests an http URL | request URL |
| cors_blocked | live request failed / console reports CORS block (wording verified against real Chromium) | console text + request |
| slow_response | live fetch/xhr takes longer than `slow_ms` | request + duration |
| same_output_for_different_inputs | live outputs are identical across variants while local outputs differ | outputs per variant |
| fallback_signal | configured header/JSON field shows the fallback value on live | header/body |
| output_differs_from_local | captured output differs from local after masks (low confidence, informational) | both outputs |

Not in v1 (do not build): stale build detection, cold start detection, cookie/SameSite analysis. List them as future work in README.

## Gallery (self-benchmark)
Tiny fixture apps under `tests/fixtures`, each with one injected deploy bug, plus a `good` app. A parametrised test asserts the expected check fires for each broken app and nothing medium-or-worse fires for `good`. `mixed_content` is tested with synthetic run data only (no local https). The README must say the gallery was written by the author, so it is a regression test, not an independent benchmark.

## Commands (target)
- `localhostage scan` — static scan of the live bundle only.
- `localhostage check` — scan + flow on both URLs + all checks; writes `runs/<timestamp>/report.json` and `report.html`.
- `localhostage retest [run-dir]` — rerun and diff against a previous run (fixed / still present / new).
- `localhostage history` — list past runs.
- `localhostage serve` — serve `runs/` on localhost so reports open in a browser.
Exit codes: 0 = no medium/high findings, 1 = at least one medium/high finding, 2 = tool error.

## After the loop (author does this by hand, NOT in PLAN.md)
Style the HTML frontend, try it on SecondLook, add the flow recorder, add a GitHub Action, record a short demo, write the final README story.
