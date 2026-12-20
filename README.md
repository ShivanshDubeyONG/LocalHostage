# LocalHostage

LocalHostage runs the same browser flow against your localhost app and your deployed app, then reports where the two behave differently, with evidence (failing requests, response bodies, screenshots).

The usual case it targets: the app works on localhost, but after deploying the frontend calls the wrong API host, a bundle still contains a localhost URL, a request returns 500 or is blocked by CORS, or the live app ignores the user's input.

## Install

Needs Python 3.11 or newer.

```
python -m venv venv
venv\Scripts\activate        # Windows (on macOS/Linux: source venv/bin/activate)
pip install -e ".[dev]"
python -m playwright install chromium
python -m pytest -q
```

The Chromium download is needed for `check`, `retest`, `demo` and the tests marked `browser`. To skip the browser tests: `python -m pytest -q -m "not browser"`.

Check the install with `localhostage --version`.

## Try it without setup

```
localhostage demo
```

This starts two tiny built-in apps on 127.0.0.1, uses the working one as "local" and a broken one as "live", runs the flow on both and prints the findings. The default broken app is `wrong_host`, which gives one high finding (`wrong_api_host`) and exit code 1. Other choices: `--broken localhost_baked`, `same_answer`, `cors_missing`, `http_500`, `undefined_url`, or `--broken none` (no bug, prints `No findings.`, exit code 0). An unknown name exits with code 2 and lists the valid ones. Results go under `runs` (`--out DIR` to change).

The demo servers stop when the command ends. The run's `report.json` records that it was a demo and which broken app it used, so `localhostage retest` on a demo run starts the same demo again and prints the fixed / still present / new diff. The built-in apps never change, so a demo retest shows the finding as still present. The servers get new random ports each time, so for demo runs the diff ignores port numbers. Runs made before this field existed are retested the normal way and exit with code 2 because their servers are gone.

## Quick start

For your own app, `localhostage init` writes a starter `localhostage.yaml` and `flows/example.flow.yaml` into the current folder. It refuses to overwrite either file (exit code 2, nothing written) and prints the next steps. The repo also has `localhostage.example.yaml` and `flows/example.flow.yaml`; the steps below use those. The flow opens `/`, types a question into `#q`, clicks `#ask`, waits for `#answer` and captures its text, once per variant. The selectors `#q`, `#ask` and `#answer` match the gallery apps, not your app, so edit them in the flow file (this also applies to the file `init` writes).

1. Copy the config and edit it:

   ```
   copy localhostage.example.yaml localhostage.yaml     # macOS/Linux: cp
   ```

   The URLs in the example (`http://localhost:5173`, `https://my-app.example.com`) are placeholders. Set `local_url`, `live_url` and `expected_api_host` (the API host the live frontend should call) to your own. The selectors in the flow file also have to match your app.

2. Static scan of the live page and its JS bundles (no browser needed):

   ```
   localhostage scan
   ```

3. Run the flow on both sides and run all checks:

   ```
   localhostage check
   ```

   With the placeholder URLs `scan` and `check` stop with `error: Could not fetch page https://my-app.example.com (ConnectError). Check the URL and that the server is running.` and exit code 2. That is expected until you edit the config.

   Example output from a real run where the live frontend called `localhost:58008` instead of the expected `127.0.0.1:58008`:

   ```
   1 finding.

   [HIGH] wrong_api_host: Live app calls an unexpected API host (confidence: high)
     The live page called localhost:58008 but expected_api_host is 127.0.0.1:58008.
     - request, live: GET http://localhost:58008/answer?q=... -> 200 (...)
     Fix: Check the API base URL setting used when the live app was built or deployed.

   Report written to runs\20261220-040429\report.json
   HTML report: runs\20261220-040429\report.html
   ```

4. Fix the app, redeploy, then repeat the last run and see what changed:

   ```
   localhostage retest
   ```

   which prints `Fixed`, `Not verified`, `Still present` and `New` lists.

5. Look at past runs:

   ```
   localhostage history
   localhostage serve
   ```

   then open http://127.0.0.1:8000/ in a browser.

## Commands

All commands: `localhostage --help`, or `localhostage <command> --help`.

Exit codes (`scan`, `check`, `retest`, `demo`):

- 0: no high or medium findings.
- 1: at least one high or medium finding.
- 2: usage or config problem, or something that stopped the run: missing config or flow file, unreachable or non-HTML live page, redirect loop, timeout, a flow step failing on both local and live, an unknown `demo` app, `init` refusing to overwrite. The message after `error:` says what to fix and no traceback is printed.

`history` and `serve` return 0, or 2 when the runs folder does not exist. A flow step that fails on only one side is not exit 2; it is reported as a `flow_step_failed` finding.

A `goto` step records the page's final HTTP status and URL, the time the response arrived (UTC) and the response's `x-request-id` header when the server sends one. The `document_http_error` evidence shows the time and request id, so the failed request can be found in the server's logs; they are not part of what `retest` compares, so a new request id does not make the same error count as fixed plus new. If the server answers that `goto` with a 5xx, that side stops there (the steps after it would only run against the error page) and the other side and the other variants still run. 2xx on local and 5xx on live is a high `document_http_error` finding that names the variant, the step and both URLs and statuses. 5xx on both sides is a medium `document_http_error_both` finding, since it is not a local/live difference. Both give exit code 1 and a report, even when the `goto` is the first step. Only explicit `goto` steps are checked: a click that lands on an error page still shows up as a later step failing. Captured outputs are only compared for variants that finished on both sides.

| Command | What it does |
| --- | --- |
| `localhostage scan [--config FILE] [--timeout SECONDS]` | Fetches the live page and its JS bundles and looks for localhost URLs baked into them (`localhost_in_bundle`) and API hosts other than `expected_api_host` (`unexpected_api_host`). Default config: `localhostage.yaml`. |
| `localhostage check [--config FILE] [--out DIR] [--timeout SECONDS]` | Runs the flow on local and live in Chromium and runs all checks (wrong API host, `undefined` in URLs, HTTP errors, failed requests, mixed content, CORS, slow responses, same output for different inputs, fallback signal, output differing from local). Writes `report.json` and `report.html` under `DIR/<timestamp>/`. |
| `localhostage demo [--broken NAME] [--out DIR]` | Runs the check on built-in apps, no setup. See "Try it without setup". |
| `localhostage init` | Writes `localhostage.yaml` and `flows/example.flow.yaml` into the current folder; refuses to overwrite. |
| `localhostage retest [RUN_DIR] [--out DIR]` | Reruns a past run with the config, flow and timeout it used, and prints what is fixed, not verified (see the limits below), still present and new. With no `RUN_DIR` it uses the latest run in `runs`. The new run is written beside the old one unless `--out` is given. |
| `localhostage history [--out DIR]` | Lists past runs with date, verdict and finding counts. |
| `localhostage serve [--port PORT] [--out DIR]` | Serves the runs folder as a small website (index of runs, each report, screenshots). Binds to 127.0.0.1 only. Default port 8000. Stop with Ctrl+C. The pages can also be opened straight from disk: `runs/index.html`, and each `report.html` from its run folder (its screenshots are the image files beside it). |

`--timeout` (`check` and `scan`) is the number of seconds to wait for a page, request or flow step. Default 10. It must be more than 0. On a slow or sleeping live server a short timeout turns into an `error:` (exit 2) or a failed-step finding, so raise it. `retest` uses the timeout the original run used (see below); `demo` always uses the default.

`--out` is always the runs folder. Its default is `runs` in the current directory. For `retest` it is where the new run goes.

Each `check` run (not `demo`) saves `replay.json` in its run folder: the timeout and the flow as LocalHostage parsed it, with the steps in order and every variant with its values. Comments and keys LocalHostage ignores are not copied. `retest` runs that saved flow, so editing, moving or deleting the flow file, or running `retest` from another folder, does not change what it repeats. The variant values are your test inputs (search terms, form values), so treat `replay.json` like the rest of the run folder (`run.json`, screenshots): keep it private and do not commit it. Runs made before `replay.json` existed still retest: `retest` prints a warning, reads the flow file named in `report.json` as it is now and uses the default timeout. A demo run is retested by starting the same demo again, as before.

## Config

Keys, as in `localhostage.example.yaml`:

- `local_url`, `live_url`, `flow`: required. A relative `flow` is looked up from the current folder, then beside the config file.
- `expected_api_host`: host (or host:port) the live frontend should call.
- `live_is_remote`: `null` means detect (a non-loopback host counts as remote).
- `slow_ms`: live API calls slower than this get flagged (default 5000).
- `masks`: extra regexes blanked out before outputs are compared.
- `fallback_signal`: optional. See the limits below.

## Gallery

`src/localhostage/demo_apps/` holds a small set of tiny apps, each with one known deployment bug, and `tests/test_gallery.py` checks that LocalHostage reports the bug: wrong API host, localhost baked into a bundle, live app that ignores the input, `undefined` in a URL, HTTP 500, and missing CORS headers. A `good` app should produce no medium or high findings.

I wrote these apps myself, after writing the checks, so this is a regression suite and not an independent benchmark. It shows the checks keep working on the cases I thought of. It says nothing about how often the tool is right on other people's apps.

## Known limits / future work

- Fallback header signal does not work. `fallback_signal` with `header:` cannot fire on a real run, because the capture step only keeps a fixed set of response headers (content-type, content-length, cache-control, location, access-control-allow-origin). The check is only tested on synthetic data. `json_field` works for fetch/XHR JSON responses, top-level fields only, and only if the body is under 2048 bytes. There is no gallery app for this check.
- Stale build detection is not built. LocalHostage can see what the deployed bundle contains, but it cannot tell whether the deployed build is older than your current code.
- Cold start detection is not built. A first request to a sleeping live server may be slow or fail. There is no warm-up or retry logic, so a slow first run can show up as a finding or a failed step.
- Cookie and SameSite analysis is not built. Each run uses a fresh browser with no cookies, and differences caused by cookies, storage or sessions are not modelled.
- Auth flows. There is no login support. Flows that need a signed-in user cannot be run.
- Recorder. Flows are written by hand in YAML. There is no recorder.
- CI. There is no GitHub Action or CI integration. Run it by hand.
- Remote deploy only partly tested. The wrong-host case in the gallery is simulated by reaching the same server as `localhost` instead of `127.0.0.1`, not a truly separate server.
- Retest diff. It matches findings by check id and the URLs/files in the evidence. A finding that moves to another URL shows as fixed plus new. The two document HTTP checks (`document_http_error`, `document_http_error_both`) are matched by check id, variant and step instead, so two variants whose goto lands on the same URL stay separate, and a new request id or time never changes the match. When one of them disappears, `retest` calls it fixed only if it replayed the saved flow and both sides reached that same step and got a 2xx at the same final URL as before. Otherwise it is listed as "not verified" with the reason: an earlier step failed, the page redirected somewhere else, it got a non-2xx status, or the old run has no saved flow or no variant and step on the finding (made by an older version). Other checks still count as fixed as soon as they are gone. Exit codes do not depend on the diff. The diff is shown in the console and baked into the retest's `report.html`, not stored in `report.json`.
- Runs index. Any subfolder of the runs folder is listed; one without a valid `report.json` shows "no valid report.json".
- Report pages. The report and the runs index are static HTML with no scripts. They follow the system light or dark setting (there is no toggle, since that would need a script) and play a short load animation every time a page opens, not once per session. The request trace marks requests that a finding cites, or that failed or ran on one side only; it does not compare response bodies. Redirects are followed but are not shown in the report. A non-HTML local page shows up as a failed-step finding, not a dedicated message.
- The flow that `init` writes uses the same selectors as the gallery (`#q`, `#ask`, `#answer`), not your app's. You have to change them.
- One layout test (`report-clean-400`) failed once in a full run. The cause was never found and it did not fail again; I suspect a transient Chromium/Windows error but cannot prove it.
- `--timeout` cannot be passed to `retest` or `demo`; `retest` reuses the original run's timeout. The package data (templates, CSS) is declared in `pyproject.toml`, but a built wheel was not tested; development use is via `pip install -e`.
- `serve` is a development convenience, not a hardened server.
