# LocalHostage

[![tests](https://github.com/ShivanshDubeyONG/LocalHostage/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ShivanshDubeyONG/LocalHostage/actions/workflows/tests.yml)
[![wheel smoke test](https://github.com/ShivanshDubeyONG/LocalHostage/actions/workflows/wheel-smoke.yml/badge.svg?branch=main)](https://github.com/ShivanshDubeyONG/LocalHostage/actions/workflows/wheel-smoke.yml)

**[LIVE DEMO](https://localhostage.onrender.com/)**

<img width="1917" height="977" alt="image" src="https://github.com/user-attachments/assets/b0f4db52-7d9f-440f-9139-7d865b393c48" />


LocalHostage runs the same browser steps against your localhost app and your deployed app and reports where they differ, with the evidence: failed requests, browser errors, page statuses and screenshots.

It is for a developer whose app works locally but not after a deploy, and who has both copies at hand: one running on localhost and one deployed at an address this PC can open. I built it for my own projects and tested it on them.

The demo plays back two recorded runs: a failure and the passing retest. In this README: **[What it caught](#what-it-caught)** · **[Try it on your app](#try-it-on-your-app)** · [Known limits](#known-limits--future-work)

## What it caught

Both are my own apps, deployed on Render and checked in December 2026.

### Indexora: HTTP 200 on both sides, but no results on live

The check opens [Indexora](https://github.com/ShivanshDubeyONG/Indexora)'s benchmark page and waits for a row in the results table, 7 steps in all. On live, all 10 requests returned HTTP 200 and the row never came. A check of status codes alone would have called it healthy. LocalHostage recorded:

- Local finished all 7 steps. Live stopped at step 6, waiting for the results row.
- A JavaScript error on live only, `Cannot read properties of undefined (reading 'toFixed')`, and the script file it came from.

<img width="1902" height="976" alt="image" src="https://github.com/user-attachments/assets/ec28eb76-425a-4d01-aab0-184eaf3cc02c" />


It took three runs to get there:

| | Local copy | Result |
|---|---|---|
| 1. First trial, in GitHub Actions | the old code | **Incomplete.** Both sides stopped at step 6 with a page error, so there was no local/live difference to report. |
| 2. On my PC, before the release | the fixed code | **Fail.** Local 7 of 7, live crashed. This is the run described above. |
| 3. After the release, in GitHub Actions | the fixed code | **Pass.** Both sides 7 of 7, no page or console errors. |

Runs [1](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50766335167) and [3](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50775908502) are public, and I started both by hand. I could not verify which commit was live in any of them. What I saw is that the live page's script changed to the one of the fixed build, and that the page now passes. The [Indexora case study](case-studies/indexora.md) has the details and what the runs do not show.

### StayGrid: the homepage loaded, the hotel search did not

StayGrid is my Django hotel-search app. Its homepage returned HTTP 200 on both sides. The hotel search worked locally and returned HTTP 500 on live. The report narrowed that down to one request: the search page itself failed on the server, before anything else loaded. It gives the address and the time to look for in the server log. The exception behind it is unknown, because I have not read that log. More in the [StayGrid case study](case-studies/staygrid.md).



*From the real report of 20 December 2026. Hosts, search inputs and variant names are replaced with placeholders; the statuses and the finding are as reported.*

The recorded demo and the demo gallery are something else: small test sites that I broke on purpose, to show what a report looks like. The automated tests and the checks of the Windows package are under [Tested install and CI](#tested-install-and-ci) and [Windows package](#windows-package).

<img width="1917" height="975" alt="image" src="https://github.com/user-attachments/assets/4711f538-431c-4fc4-96f9-a3550be9954e" />


## Try it on your app

You need 64-bit Windows, your app running on that PC, and a deployed copy it can open. LocalHostage cannot log in, so pick a page that works signed out. To look first, the [recorded demo](https://localhostage.onrender.com/) shows a failing run and the passing retest.

1. [Download the Windows installer](https://github.com/ShivanshDubeyONG/LocalHostage/releases/download/v0.2.0/LocalHostage-0.2.0-windows-x64-setup-unsigned.exe) (0.2.0, unsigned preview, 147 MB) and run it. It installs for you only and asks for no administrator password.
2. Open LocalHostage from the Start menu. It has its own window.
3. Start your app as usual.
4. Enter its localhost address, the address of the deployed copy and a route such as `/search`. Choose Run comparison.

The preview is not code-signed, so expect a question on the way. Edge held the download back as "isn't commonly downloaded": Keep in its … menu, then Show more, leads to Keep anyway. With Chrome, Windows asked instead, with "Windows protected your PC": More info leads to Run anyway. A PC with Smart App Control on may block it. I tried these steps with the published file on a freshly installed Windows 11 in a virtual machine. The older [portable ZIP 0.1.0](https://github.com/ShivanshDubeyONG/LocalHostage/releases/download/v0.1.0/LocalHostage-0.1.0-windows-x64.zip) (204 MB) needs no installation. It opens the dashboard in your browser and is not signed either. For other systems, [install the command line tool](#install-the-command-line-tool).

This first check is a Quick Check. It opens one route on both sides and compares page status, redirects, failed requests and browser errors, with a screenshot of each. It does not type or click, and a pass says nothing about other pages or whether the content is right.

<img width="1072" height="846" alt="image" src="https://github.com/user-attachments/assets/90491245-cbac-4720-8a4d-984125d46d55" />


## Use it again after each deploy

The check worth keeping is one that uses the page. For a search: open the page, type a query, submit it, and check that a results row appears. A page that answers HTTP 200 with an empty list fails that check.

1. Save it once with "Save a flow" ([guide with an example](https://localhostage.onrender.com/save-a-flow.html)), or with `localhostage save-flow`. It types and clicks for real on the live site, so leave out steps that buy, send or delete something.
2. After a deploy, with your local copy running, run it from New check.
3. If it fails, fix the app, deploy again and choose **Retest** on that run. It repeats the same steps on the same two addresses and lists what is fixed, still present, new or not verified.

The same flow runs in CI with `localhostage check --ci`, in a job that starts the local copy itself. The two hosted Indexora runs did that. It is not a deploy hook: nothing in this repo starts by itself after a deploy. See [Post-deploy check in GitHub Actions](#post-deploy-check-in-github-actions).

## Install the command line tool

For other systems than Windows, for CI, or to work on it. Not on PyPI yet. Needs Python 3.11 or newer. I develop and run the full test suite on Windows 11; the installed wheel is also smoke-tested on Linux in CI (see "Tested install and CI" below).

```
git clone https://github.com/ShivanshDubeyONG/LocalHostage
cd LocalHostage
python -m venv venv
venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
pip install -e ".[dev]"
python -m playwright install chromium
```

## Quick Check: one route, no config

Start your app locally, then point LocalHostage at it and at the deployed copy:

```
localhostage check --local http://localhost:5173 --live https://your-app.onrender.com --path /search
```

It opens `--path` (default `/`) on both in Chromium and records each side's final status and URL, redirects, failed requests and console errors, then prints the clearest difference first. Local 200 and live 500 on `/search`, for example, is a high `document_http_error` that names the route, shows both statuses and points you at the live server's log for that request. LocalHostage does not see your server, so it does not guess why the server failed.

- `--local` and `--live` are base URLs (`http://localhost:5173`, not `http://localhost:5173/search`); the route goes in `--path`. Both are required.
- Quick Check reads no YAML and writes nothing outside the run folder. If a `localhostage.yaml` is in the folder it says so and ignores it. `--config` together with `--local`/`--live` is refused (exit 2), and so is `--path` without them, so a run never quietly uses the wrong target.
- The static scan of the live page and its scripts is extra evidence. If it cannot fetch something (a missing bundle, a 500 page) the run still compares the two pages, and the output says `static scan skipped` with the reason.
- If a side cannot be opened at all (server not running, wrong port, timeout) the run is **blocked**: the error names the side and URL, the evidence that was collected is still saved, and the report says blocked instead of pass. Exit code 2.
- `localhostage retest` on a Quick Check run repeats the same targets, route and timeout, no YAML needed.
- In Git Bash, prefix the command with `MSYS_NO_PATHCONV=1`; otherwise Git Bash turns `/search` into a Windows path before LocalHostage sees it.

### What a pass covers

A pass is only about what ran, and every run says what that was. In the dashboard a Quick Check with no findings reads `No differences found on /`, `Local 200 · Live 200`, `1 route checked · 0 interactions`, and then names what was not checked: other pages, signing in, anything behind a click, and whether the page shows the right content. `report.html` is headed `No findings on /` and shows `1 route checked · 0 interactions executed` and "Other routes and flows were outside this run."; the CLI prints the same as a `Scope:` line, with a comma instead of the dot. For a saved flow the counts come from the steps that ran on both sides, and steps that never ran (because an earlier one failed) are listed as `Not run: ...`.

Page errors and console errors are listed on every run, passing or not, under "Browser errors". Each one says whether it was seen on both sides (so it is not a local/live difference), on one side only, or cannot be compared because the other side never got past its first step, and links to the side's error list in the report. Origins are left out when matching, since local and live run on different hosts. These errors are shown for information: an error on both sides adds no finding and does not change the verdict or the exit code. A page error on live only is still the medium `page_error_live` finding.

## Save a check for the broken interaction

When Quick Check shows a difference, save the interaction you care about as a flow so you can repeat it after every deploy. `save-flow` asks for each part on a terminal, or takes flags:

```
localhostage save-flow --from-run runs/20261221-022755 --name search \
  --input "#q" --value "rice" --submit click --button "#go" \
  --result "#results" --expect "Results for rice"
```

`--from-run` takes the local URL, live URL and route from a Quick Check run; without it, give `--local`, `--live` and `--path`. `--submit` is `click` (needs `--button`), `enter` (presses Enter in the input) or `none`. `--expect` is text the result element must contain; leave it out to only wait for the element. It writes `flows/search.flow.yaml` (plain YAML with a comment saying what it does) and `localhostage.yaml`, or `localhostage.search.yaml` if a config is already there. It never overwrites a file.

The expected text is a real assertion: a page that answers 200 but shows the wrong result fails that step. If it fails on live and not on local, that is a high `flow_step_failed` finding with the expected and the actual text; if it fails on both, the run is incomplete (exit 2), since the flow itself is probably wrong.

Only save public interactions: no logins, no forms that create, change or delete data. LocalHostage runs the steps on your production site exactly as written.

### The loop: deploy, check, save, retest

1. Deploy. Something looks wrong.
2. `localhostage check --local http://localhost:5173 --live https://your-app.onrender.com --path /search` to see where the two differ.
3. `localhostage save-flow --from-run runs/<that run> ...` to keep the interaction that broke.
4. Fix and redeploy, then `localhostage retest` (repeats the latest run) or `localhostage check --config localhostage.yaml` (runs the saved flow again).

You can run this on demand after a deploy today, from the dashboard or with the commands above. In CI the saved interaction is `localhostage check --ci --config localhostage.yaml`. Nothing here runs by itself: the hosted workflow in this repo is started by hand, and running it automatically needs a trigger on a successful deploy and a baseline app the runner can reach (see "Post-deploy check in GitHub Actions").

If you deploy with your own script, you can add the check to the end of it:

```
# after the deploy finishes and your local app is running
localhostage check --config localhostage.yaml --timeout 60 || echo "live differs from local, see runs/"
```

Exit code 0 means no high or medium difference, 1 means a difference, 2 means the check could not compare everything (see Exit codes below). A Render free instance can take close to a minute to wake up, so give it a long `--timeout`.

## Dashboard and reports

`localhostage serve` starts a small web app on http://127.0.0.1:8000/ that uses the same engine as the CLI:

- **New check**: Local URL, Live URL, Route and Run comparison at the top (a Quick Check, with a timeout field). The form takes what you would paste: `localhost:5173` becomes `http://localhost:5173` and `my-app.onrender.com` becomes `https://my-app.onrender.com`. Anything that could be either (another port, a network address, a name without a dot) needs its scheme, and a message in the field says so. The command line still asks for full URLs. "After deploying" under the form opens three short steps and the matching commands. The large name is decoration: solid on the local side, hollow on the live side. When the page opens, the live side slides over it once and back. Below it, one row for each of your last five projects (the name comes from the live address: `my-shop-a1b2.onrender.com` is "My shop", and its frontend and API on two such addresses count as one). The row counts the newest run of each check and shows the worst verdict among them; a project with several checks opens to list them, one with a single check opens that run. Then the saved flows it finds next to where you started it (`localhostage.yaml` and `localhostage.<name>.yaml`, never the shipped `localhostage.example.yaml`), each under the name written in its flow file with a Run button; the file, both URLs and the timeout are under Details. Run starts exactly the flow on its row: if the files changed since the page was opened, it says so and starts nothing. Demo apps are only linked from here. While a check or a retest runs, its page keeps the project, the route and what you submitted on screen, with one status under them: the stage it has reached (page source, local, live, report) and how long it has been going. If LocalHostage itself fails, the page says at which stage and why, and that this is not a result.
- **History**: all your runs by project, the project that ran last on top and its newest run first. Every row is two lines on the same four columns: what was checked as a short name ("Hotels" for `/hotels/?location=Goa&guests=2`, or the name of the flow) over the kind of run and its address, the verdict, what happened ("Live returned HTTP 500") over the next fact ("Local returned HTTP 200"), and when. The address shows the path, the first query value and how many more there are; the full one is on the run's page. A blocked run names the side and the reason it recorded, like "Live did not open" over "Timed out". Two runs that would read the same show their seconds. "Use targets" on an earlier Quick Check fills New check with its URLs, route and timeout and waits for you; Retest on the run's page repeats it as it was. The whole row opens the run, where the run id is. Only folders named like a run with a readable `report.json` and a known verdict are listed. Anything else in the runs folder stays on disk and is left out.

<img width="1917" height="977" alt="image" src="https://github.com/user-attachments/assets/aa527732-f0b1-414a-a21e-f7b1c1defabd" />


- **Demo gallery**: the built-in demo apps, each with a plain title, one line on what it shows, the check it triggers and a Run demo button, and the demo runs under them. Demo runs never mix with your own runs.
- **A run**: a small header says which run it is: the project, the route or the name of the flow, the verdict, the time and both hosts. A blocked or incomplete run has a dashed ochre label and says "Not a pass". Then four tabs, each a real link, all built the same way: one line that says the outcome, the facts under it, then the details. In a flow with variants, each result names the variant it belongs to. A tab shows how many items need a look.
  - **Overview**: what happened, like "Live returned HTTP 500", with a button to the exact step, request or console error; then where to look first, what the run cannot tell and how to verify the fix, all filled from what it recorded. Full URLs, times, request ids, code snippets and what ran are folded away under Private evidence. When there is something to compare, a table has every step and browser error on Local and on Live. Then a startup retry if one ran, and the other findings.
  - **Requests**: flagged by a finding or failed first, then made on only one side (not a failure by itself), then matched. Each row opens to the full URLs.
  - **Steps & Console**: the failed step with its exact reason, then every console and page error with whether the other side had it too or never got that far, then every step on both sides, then screenshots.
  - **Retest**: run it again and see what is still present, new, not verified or fixed. A finding that is not verified says why.

While a run is going, its page reloads every 2 seconds and then opens the result. Each run still writes the standalone `report.html`, which is one file with inlined CSS and no network requests.

Each finished run has two outputs on its page:

- **Download shareable summary**: `localhostage-summary-<run>.json`, the same allowlisted JSON as `localhostage export` (verdict, coverage counts, check states, check ids, severities, HTTP statuses and per-side counts). No URLs, page text, headers, cookies, file names or variant names. A run whose report has no known verdict gets no download.
- **Full report** (marked private evidence): the standalone `report.html`, with your URLs, page text, requests and screenshots. Keep it on your machine.

What it will and will not do: it listens on 127.0.0.1 only, refuses requests whose Host header is not 127.0.0.1 or localhost on its port, and refuses any form post without its own Origin and a per-start token. The only actions are Quick Check, run a listed saved flow, run a named demo and retest a listed run; inputs are validated the same way as on the CLI, saved flows are picked by their place in the list, and the file name on the row must still match (it is compared, never opened as a path from the browser), and from a run folder it serves only `report.html`, screenshots and the summary it builds from `report.json` (never `report.json`, `run.json`, `replay.json` or `retest.json` themselves). The pages have no scripts.

## Demo gallery (built-in fixture apps)

The demo apps are tiny apps I wrote, each with one known deployment bug. They show what LocalHostage reports; they are not your app and say nothing about how well it does on real projects. They are also in the dashboard's Demo gallery, kept apart from your own runs.

```
localhostage demo
```

`localhostage demo` starts two tiny built-in apps on 127.0.0.1, uses a working one as "local" and a broken one as "live", runs a flow on both and prints the findings. The default broken app calls the wrong API host, so you get one high `wrong_api_host` finding and exit code 1. `localhostage demo --broken none` uses two working apps: `No findings.`, exit code 0. Each run writes `runs/<timestamp>/report.json` and `report.html`; open the HTML file in a browser, or run `localhostage serve` and go to http://127.0.0.1:8000/.

More demo options: `--broken localhost_baked`, `same_answer`, `cors_missing`, `http_500` or `undefined_url`. An unknown name exits with code 2 and lists the valid ones. `--out DIR` changes the runs folder. The demo servers stop when the command ends. The run's `report.json` records which demo app it used, so `localhostage retest` on a demo run starts the same demo again; the built-in apps never change, so the finding shows as still present. The servers get new random ports each time, so for demo runs the diff ignores port numbers. Demo runs made before this field existed are retested the normal way and exit with code 2 because their servers are gone.

## Write a flow by hand (YAML)

For longer flows than `save-flow` writes (several steps, variants with different inputs, captured outputs), write the config and flow yourself.

`localhostage init` writes a starter `localhostage.yaml` and `flows/example.flow.yaml` into the current folder. It refuses to overwrite either file (exit code 2, nothing written) and prints the next steps. The repo also has `localhostage.example.yaml` and `flows/example.flow.yaml`; the steps below use those. The flow opens `/`, types a question into `#q`, clicks `#ask`, waits for `#answer` and captures its text, once per variant. The selectors `#q`, `#ask` and `#answer` match the demo apps, not your app, so edit them in the flow file (this also applies to the file `init` writes).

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

   With the placeholder URLs `scan` stops with `error: Could not fetch page https://my-app.example.com (ConnectError). Check the URL and that the server is running.` and exit code 2. `check` prints `error: Could not open the local URL http://localhost:5173: ... ERR_CONNECTION_REFUSED ...` and the same for the live URL, saves a run with the verdict `blocked` and exits with code 2. That is expected until you edit the config.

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

   which prints `Fixed`, `Not verified`, `Still present` and `New` lists. The exit code comes only from the new run's findings, so a retest can exit 0 and still list a page error under `Not verified`: the page no longer returns a 5xx, but the rerun did not show it loading at the same place (for example an earlier step failed). If live now redirects somewhere else, the old error is listed under `Not verified` and the redirect shows up as a new medium `redirect_differs`, so that retest exits 1. Read that list before you call the bug fixed.

5. Look at past runs:

   ```
   localhostage history
   localhostage serve
   ```

   then open http://127.0.0.1:8000/ in a browser.

To run the tests: `python -m pytest -q`. The tests marked `browser` need the Chromium download; to skip them: `python -m pytest -q -m "not browser"`.

## The StayGrid run in detail

The screenshot under [What it caught](#what-it-caught) is one of the two findings of the "after" report below. On 20 Dec 2026 I ran LocalHostage against StayGrid with a flow that does two hotel searches (two cities, as two variants): open the `/hotels/` search page, wait for the heading and the results count, and capture both. Locally both searches returned HTTP 200 and showed 11 and 6 results. On the deployed site both search pages returned HTTP 500.

- Before (commit `8addfc3`, `--timeout 60`): the report had two high `flow_step_failed` findings, "step 4 (wait_for .results-count strong) failed on live: Page.wait_for_selector: Timeout 60000ms exceeded", after each search waited the full 60 seconds. It also compared the live error page's heading, "Server Error (500)", with the local results heading as an info `output_differs_from_local` finding. The 500 itself was not a finding, and the run summary called the failed step "step 3" while the finding said "step 4".
- After (commit `5cd1ed2`, same config and flow, same day): two high `document_http_error` findings, "The page returned HTTP 500 on live but HTTP 200 on local", each naming the search, step 1 (the `goto`), both URLs and both statuses. The live side stopped at that `goto` instead of waiting for a selector on the error page, and there was no timeout or output-difference finding. Both runs exited with code 1.

What this does not show: I do not know why the deployed search returns 500. The deployed service's logs were not checked, so the root cause is unknown, and no fix to StayGrid was made or tested. It shows LocalHostage pointing at the failing page request, not finding the bug.

Short notes on later real runs (StayGrid and my other app, Indexora), including what each run did not cover, are in [case-studies/](case-studies/).

## Why I built it

My SecondLook project (a Vite frontend with a FastAPI backend) worked on localhost. Deployed, the site loaded and accepted questions, but every question got the same answer. It could have been a wrong backend URL, old backend code or a fallback mode, and I had no quick way to tell which. I never found out what the cause was. LocalHostage is the tool I wanted then; I have not shown that it would have found that bug.

## Post-deploy check in GitHub Actions

[`docs/examples/post-deploy.yml`](docs/examples/post-deploy.yml) is a copyable, manually triggered workflow that runs `localhostage check --ci` and uploads only the JSON summary; [`docs/post-deploy.md`](docs/post-deploy.md) explains it. A hosted runner cannot reach your laptop's localhost, so the baseline has to be started inside the runner.

The commands, once the wheel is installed (the output folder is private, the summary is what you share):

```
localhostage check --ci --local http://127.0.0.1:8000 --live https://your-app.example --path /pricing --out runs > summary.json
localhostage check --ci --config localhostage.yaml --out runs > summary.json
localhostage export runs/<run folder> > summary.json
```

With `--ci`, stdout is exactly one JSON object and nothing else; messages go to stderr. The object has `schema_version`, `verdict` (`pass`, `fail`, `blocked` or `incomplete`), coverage, findings by check id and severity, and `exit_code`. Exit codes:

| Exit | Meaning |
| --- | --- |
| 0 | pass |
| 1 | a high or medium finding |
| 2 | a side could not be opened, the run is incomplete, or the input or config is invalid |

Invalid input, including a bad option such as `--timeout abc` or an unknown flag, still prints one JSON object (`verdict` `blocked`, `error` `invalid_input`) and exits 2. The message on stderr is fixed text and does not repeat what you typed; run the same command without `--ci` to see argparse's usual error. The shell must keep that exit code: redirect with `>`, do not pipe into `tee` without `pipefail`.

The JSON summary is the shareable part: it is built from an allowlist of fields and has no URLs, page text, headers, cookies or request bodies. The run folder (`report.html`, `report.json`, screenshots, captured requests) is private evidence from your own app. Keep it local and do not upload it. `export` makes the same summary from an existing run folder.

Verified: the installed-wheel smoke test (below) runs `check --ci` from outside the checkout against throwaway local servers and checks exit 0 (pass), 1 (the live side returns HTTP 500), 2 (live port closed) and 2 (invalid URLs), that stdout parses as one JSON object each time, and that the summary can be written to a file. The fixture tests in `tests/test_check_ci.py` and `tests/test_postdeploy_workflow.py` cover the same codes through the workflow's own compare step. Not verified: this example file running on GitHub, and any hosting provider's deploy hook. All of the above is integration coverage on fixtures. A separate, manually dispatched workflow did install LocalHostage with `pip install git+...` and run a saved flow in a hosted runner against my Indexora app: see [case-studies/indexora.md](case-studies/indexora.md).

## Tested install and CI

LocalHostage is not on PyPI. On 21 Dec 2026 I built a wheel from commit `89f8ec0` (`pip wheel . --no-deps` on a `git archive` export of that commit), installed `localhostage-0.1.0-py3-none-any.whl` with a plain `pip install` into a fresh Python 3.11.9 venv outside the checkout on Windows 11, and installed Chromium with `python -m playwright install chromium` into a separate folder. Run from outside the checkout, `localhostage` was imported from that venv's site-packages, and:

- `localhostage --version` printed `localhostage 0.1.0`.
- `localhostage demo --broken none` printed `No findings.` and exited 0.
- `localhostage demo --broken wrong_host` reported one high `wrong_api_host` and exited 1.
- `localhostage retest` on that run listed `wrong_api_host` as still present and exited 1.

All three `report.json` files parsed, and the runs index and the three reports rendered in Chromium with their bundled CSS.

CI repeats this check on every push to `main` and on pull requests: [`.github/workflows/wheel-smoke.yml`](.github/workflows/wheel-smoke.yml) runs on `windows-latest` and `ubuntu-latest` with Python 3.11. Each job builds the wheel, installs it into a fresh venv, installs Chromium (with its system packages on Linux) and runs [`.github/scripts/smoke_installed.py`](.github/scripts/smoke_installed.py) from outside the checkout. The script checks that `localhostage` is imported from site-packages and that its templates, CSS and demo files are installed, runs `--version`, `demo --broken none` (exit 0), `demo --broken wrong_host` (exit 1, `wrong_api_host`) and `retest` on that run (exit 1, still present), then parses the three `report.json` files and checks that each `report.html` and the runs index have their CSS inlined. It starts the installed `localhostage serve` and opens New check and the four tabs of a run. It then runs `check --ci` by name (found on `PATH` through the venv's scripts folder) from the same outside folder against local throwaway servers and checks the exit codes 0, 1, 2 and 2, the JSON on stdout and the summary file. Both jobs passed for commit `d6a9678`: [run 50669932308](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50669932308). That run came before the `--ci` part was added. With it, both jobs passed for commit `12c1e86`: [run 50763106778](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50763106778), where the installed `check --ci` gave exit 0, 1, 2 and 2 on Windows and Ubuntu. The dashboard tabs were added on 23 Dec 2026, and both jobs passed with them for commit `74e33ce`: [run 51395896289](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/51395896289).

That job is a smoke test with the built-in demo apps only. The pytest suite has its own workflow, [`.github/workflows/tests.yml`](.github/workflows/tests.yml): a fast job on `ubuntu-latest` and `windows-latest` that first checks the `browser` marker selects a non-empty group on both sides, then runs every test not marked `browser` with no Chromium installed (so a browser test that is missing its marker fails there), and a full job on `ubuntu-latest` that installs Chromium and runs everything. Its first run on GitHub found a test that only passed on Windows (it took the first entry of the runs folder as the run, and Linux listed `index.html` first); after that fix both workflows passed for commit `188e67e`: [tests run 50686682801](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50686682801) (fast jobs on Ubuntu and Windows, full suite with Chromium on Ubuntu) and [wheel smoke run 50686682811](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50686682811). Locally on Windows 11 with Python 3.11.9 at commit `d0b83d9`: the full suite passed (522 tests, about 13 minutes), the 421 tests not marked `browser` passed with Playwright pointed at an empty browsers folder, and a wheel built from a `git archive` of that commit passed `smoke_installed.py` in a fresh venv. On 24 Dec 2026 both workflows passed for commit `d2deac3`: [tests run 51653747070](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/51653747070), 1209 tests in the full suite on Ubuntu and 868 without a browser on Ubuntu and Windows. Not tested: macOS, and the tool itself on Python versions other than 3.11 (the showcase build below also ran on 3.14).

## Commands

All commands: `localhostage --help`, or `localhostage <command> --help`.

Exit codes (`scan`, `check`, `retest`, `demo`):

- 0: no high or medium findings.
- 1: at least one high or medium finding.
- 2: the run could not compare local and live fully, or never started: a usage or config problem (missing config or flow file, `--config` mixed with `--local`/`--live`, an unknown `demo` app, `init` refusing to overwrite), a **blocked** run (a side could not be opened: not running, refused, timeout) or an **incomplete** run (a flow step failed on both local and live, so the rest was not compared). The message after `error:` says what to fix and no traceback is printed. Blocked and incomplete runs still write `report.json` and `report.html` with what was collected; their verdict is `blocked` or `incomplete`, never `pass`. Exit 2 wins over 1: findings from an incomplete run are listed but do not cover the whole flow.

The static scan never causes exit 2 for `check`: when it fails the run goes on and the scan is listed as skipped (`report.json` has a `checks` list with what ran and what was skipped). `scan` on its own still exits 2 when it cannot fetch the page.

`history` returns 0, or 2 when the runs folder does not exist. `serve` creates the runs folder if it is missing and returns 0 when stopped, or 2 when the port is taken. A flow step that fails on only one side is not exit 2; it is reported as a `flow_step_failed` finding.

A `goto` step records the page's final HTTP status and URL, the time the response arrived (UTC) and the response's `x-request-id` header when the server sends one. The `document_http_error` evidence shows the time and request id, so the failed request can be found in the server's logs; they are not part of what `retest` compares, so a new request id does not make the same error count as fixed plus new. If the server answers that `goto` with a 5xx, that side stops there (the steps after it would only run against the error page) and the other side and the other variants still run. 2xx on local and 5xx on live is a high `document_http_error` finding that names the variant, the step and both URLs and statuses. 5xx on both sides is a medium `document_http_error_both` finding, since it is not a local/live difference. Both give exit code 1 and a report, even when the `goto` is the first step. Only explicit `goto` steps are checked: a click that lands on an error page still shows up as a later step failing. Captured outputs are only compared for variants that finished on both sides.

| Command | What it does |
| --- | --- |
| `localhostage scan [--config FILE] [--timeout SECONDS]` | Fetches the live page and its JS bundles and looks for localhost URLs they are configured to call (`localhost_in_bundle`; the word alone is not one, see the limits) and API hosts other than `expected_api_host` (`unexpected_api_host`). Default config: `localhostage.yaml`. |
| `localhostage check --local URL --live URL [--path /ROUTE] [--out DIR] [--timeout SECONDS]` | Quick Check: opens one route on both sides, no config (see the top of this file). |
| `localhostage check [--config FILE] [--out DIR] [--timeout SECONDS]` | Runs the flow on local and live in Chromium and runs all checks (page status and redirects that differ, static files failing on live, live-only page and console errors, wrong API host, requests from the live page to localhost, `undefined` in URLs, HTTP errors, failed requests, mixed content, CORS, slow responses, same output for different inputs, fallback signal, output differing from local). Writes `report.json` and `report.html` under `DIR/<timestamp>/`. |
| `localhostage demo [--broken NAME] [--out DIR]` | Runs the check on built-in apps, no setup. See "Demo gallery". |
| `localhostage save-flow [--from-run RUN_DIR] [--name ...] [--result SELECTOR] [--expect TEXT] ...` | Saves one public interaction as `flows/NAME.flow.yaml` plus a config, asking on a terminal for anything missing. See "Save a check for the broken interaction". |
| `localhostage init` | Writes `localhostage.yaml` and `flows/example.flow.yaml` into the current folder; refuses to overwrite. |
| `localhostage retest [RUN_DIR] [--out DIR]` | Reruns a past run with the config, flow and timeout it used, and prints what is fixed, not verified (see the limits below), still present and new. With no `RUN_DIR` it uses the latest run in `runs`. The new run is written beside the old one unless `--out` is given. |
| `localhostage history [--out DIR]` | Lists past runs with date, verdict and finding counts. |
| `localhostage serve [--port PORT] [--out DIR]` | Starts the dashboard on http://127.0.0.1:8000/ (see "Dashboard and reports"). Binds to 127.0.0.1 only. Stop with Ctrl+C. The standalone pages still work straight from disk: `runs/index.html`, and each `report.html` from its run folder (its screenshots are the image files beside it). |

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

Flow steps (one per list item, run in order; `${name}` is replaced by the variant's value):

- `goto: /path`: open a page on the side's base URL.
- `fill: {selector: "#q", value: "text"}`: type into a field.
- `click: "#go"`: click an element.
- `press: {selector: "#q", key: Enter}`: press a key in an element.
- `wait_for: "#results"`: wait until the element appears.
- `expect_text: {selector: "#results", text: "rice"}`: fail the step unless the element contains the text (within `--timeout`). The failure message shows what it contained instead.
- `capture: {name: answer, selector: "#answer"}`: save the element's text so local and live outputs can be compared.

## Gallery (regression coverage)

`src/localhostage/demo_apps/` holds a small set of tiny apps, each with one known deployment bug, and `tests/test_gallery.py` checks that LocalHostage reports the bug: wrong API host, localhost baked into a bundle, live app that ignores the input, `undefined` in a URL, HTTP 500, and missing CORS headers. A `good` app should produce no medium or high findings.

I wrote these apps myself, after writing the checks, so this is a regression suite and not an independent benchmark. It shows the checks keep working on the cases I thought of. It says nothing about how often the tool is right on other people's apps.

## Live startup retry (`--retry-live-once`)

Opt-in flag for Quick Check (`localhostage check --local URL --live URL --retry-live-once`). Without it nothing changes. It is rejected together with `--config`, so saved flows never use it.

When it retries: only the first browser navigation to the live URL, and only if that navigation timed out or returned HTTP 502, 503 or 504. It waits 3 seconds (a constant in `startup_retry.py`) and navigates once more. It never retries HTTP 429, a plain 500, other browser errors, a wrong page, localhost, or anything after the first page load. There is no hidden request before the first attempt; the browser goes first and the static scan runs after it. After a timeout the browser first goes to `about:blank` (no network request) because Chromium otherwise fails the second navigation at once without sending anything.

What "recovered" means: the second navigation got a response below HTTP 400. The report says "Recovered on retry" only then, "Failed again" if the second try also failed, and "Not retried" if the first failure was not eligible.

How timing is measured: for each attempt, the time from calling the navigation until it answered or gave up, in milliseconds. The 3 second wait is not included.

Why the first failure stays visible: a visitor who arrived at that moment would have seen it. A recovered 502/503/504 adds a high `live_first_load_failed` finding, so the exit code stays 1; a recovered timeout keeps the run incomplete (exit 2). Both attempts are saved in the live `run.json`, shown in the console, dashboard and `report.html`, and (as status codes, fixed result names and millisecond numbers only, no URLs or error text) in the `--ci` JSON under `startup_retry`. The flag is saved in `replay.json` only when on, so `retest` repeats it and older runs load as off.

What it does not do: it does not diagnose cold starts. A second success shows the page can load; it does not show that the server was asleep, deploying or restarting. Read the live server log for the time of the first request.

Small reproducible example, using the fixture server in `tests/flaky_site.py` (a site whose first request for `/` gets a 503, then 200):

```
python -c "import sys; sys.path.insert(0, 'tests'); from flaky_site import FlakySite; import time; print(FlakySite(['503'], '200').start().url, flush=True); time.sleep(300)"
```

Copy the printed URL, start any other site as local (for example `python -m http.server 8000`), then in another terminal:

```
localhostage check --local http://localhost:8000 --live <printed URL> --retry-live-once
```

On Windows 11 with the installed wheel this printed "Recovered on retry" (HTTP 503, then HTTP 200), one high `live_first_load_failed` finding and exited 1. A persistent 503 printed "Failed again" and exited 1; a first 429 printed "Not retried" and exited 1. Without the flag, the static scan reaches the site before the browser does and takes the 503 itself, so that first request does not show up as a browser failure; this is a quirk of the scripted fixture.

What was verified: `.github/scripts/smoke_installed.py` builds on fixtures only. From outside the checkout it runs `check --ci --retry-live-once` on the installed wheel against local scripted servers for the recovered, persistent and not-retried cases, and checks the exit code, verdict, attempt statuses, no URL in the `startup_retry` JSON and the flag in `replay.json`. The wheel-smoke workflow runs this script on the GitHub runners, and [run 50813881935](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50813881935) was successful. Not tested: any real deployment, and macOS. Real deploy validation of the retry flag is still pending.

## Known limits / future work

- Fallback header signal does not work. `fallback_signal` with `header:` cannot fire on a real run, because the capture step only keeps a fixed set of response headers (content-type, content-length, cache-control, location, access-control-allow-origin). The check is only tested on synthetic data. `json_field` works for fetch/XHR JSON responses, top-level fields only, and only if the body is under 2048 bytes. There is no gallery app for this check.
- Localhost in deployed scripts. The static scan reads text, it does not run the code. A localhost URL is a high finding when the script requests it, builds request addresses from it, or stores it under a name like `baseURL` or `apiUrl`. A test such as `url.indexOf("localhost")`, a comment or a text on the page is not reported. In between (a URL in a `? :`, after `||`, in an exported constant, or a default inside a library) it is a low finding, "use unclear", that leaves the verdict as it is. So it can miss a real endpoint that is put together from pieces, split over two files or written in an inline script, and a library default stored under a name like `baseURL` still counts as configured. A request to localhost that the live page sends while the check runs is a finding of its own (`live_requests_localhost`), however the address was made; WebSocket connections are not recorded. A saved run keeps the verdict of the version that made it: retest it for a current one.
- Stale build detection is not built. LocalHostage can see what the deployed bundle contains, but it cannot tell whether the deployed build is older than your current code.
- Cold start detection is not built. A first request to a sleeping live server may be slow or fail, and a slow first run can show up as a finding or a failed step. The opt-in `--retry-live-once` (see "Live startup retry") gives evidence about one retry; it does not say why the first try failed.
- Cookie and SameSite analysis is not built. Each run uses a fresh browser with no cookies, and differences caused by cookies, storage or sessions are not modelled.
- Auth flows. There is no login support. Flows that need a signed-in user cannot be run.
- Recorder. `save-flow` writes simple flows (open a page, optionally type and submit, expect a result). Anything longer is written by hand in YAML. There is no recorder.
- CI. See "Tested install and CI" for what runs where and what has actually passed on GitHub.
- Remote deploy only partly tested. The wrong-host case in the gallery is simulated by reaching the same server as `localhost` instead of `127.0.0.1`, not a truly separate server.
- Retest diff. It matches findings by check id and the URLs/files in the evidence. A finding that moves to another URL shows as fixed plus new. The two document HTTP checks (`document_http_error`, `document_http_error_both`) are matched by check id, variant and step instead, so two variants whose goto lands on the same URL stay separate, and a new request id or time never changes the match. When one of them disappears, `retest` calls it fixed only if it replayed the saved flow and both sides reached that same step and got a 2xx at the same final URL as before. Otherwise it is listed as "not verified" with the reason: an earlier step failed, the page redirected somewhere else, it got a non-2xx status, or the old run has no saved flow or no variant and step on the finding (made by an older version). A finding of the static scan is "not verified" when the scan did not run this time, and also when it came from an older version and only quotes the word localhost: there was nothing to fix. Other checks still count as fixed as soon as they are gone. Exit codes do not depend on the diff. The diff is shown in the console, baked into the retest's `report.html` and saved as `retest.json` beside its `report.json` (with the name of the run it was compared to), not in `report.json` itself.
- What a finding means. It is a likely cause with a confidence level, not a proven root cause. The built-in demo apps were written by me after the checks, so they show that the checks still work on known cases, not how often the tool is right on your app.
- Runs index. The static `runs/index.html` and `localhostage history` list every subfolder of the runs folder; one without a valid `report.json` shows as unreadable there. The dashboard leaves those out.
- Report pages. The report and the runs index are static HTML with no scripts. They follow the system light or dark setting (there is no toggle, since that would need a script) and play a short load animation every time a page opens, not once per session. The request trace marks requests that a finding cites or that failed on one side; one that only one side made gets a hollow mark and is counted apart. It does not compare response bodies. A report keeps the look it was written with, so older runs still open with the older design. A goto step records its redirect chain (in `run.json`), and `redirect_differs` shows it when local and live end on different paths; the request table lists each hop as its own request. A non-HTML local page shows up as a failed-step finding, not a dedicated message.
- The flow that `init` writes uses the same selectors as the gallery (`#q`, `#ask`, `#answer`), not your app's. You have to change them.
- One layout test (`report-clean-400`) failed once in a full run. The cause was never found and it did not fail again; I suspect a transient Chromium/Windows error but cannot prove it.
- `--timeout` cannot be passed to `retest` or `demo`; `retest` reuses the original run's timeout. Packaged installs are tested only as described in "Tested install and CI" (a wheel on Windows by hand, and on Windows and Linux in CI); development use is via `pip install -e`.
- `serve` is a local development tool, not a hardened server. It checks the Host header, the Origin and a form token, and only runs the fixed operations listed under "Dashboard", but it has no login: anything that can send requests from this machine as a page on 127.0.0.1 could start a run. Do not forward its port. Only one run goes at a time, and the list of runs in progress is lost when it stops.

## Windows package

```
venv\Scripts\python packaging\windows\build.py
venv\Scripts\python packaging\windows\check.py dist\LocalHostage-0.2.0-windows-x64.zip
```

`build.py` writes `dist\LocalHostage-<version>-windows-x64.zip` and a `.sha256` file. It needs Windows x64 and pip, nothing to install: it puts together Python from python.org and the packages in `packaging/windows/requirements.txt` (all pinned by checksum), the browser that the pinned Playwright downloads for itself, and `LocalHostage.exe`, a small launcher compiled with the C# compiler that comes with Windows. Run it from a clean checkout.

`check.py` uses that ZIP like somebody without developer tools: extracted to a new folder with a space in its path, with an empty user profile and only Windows on the `PATH`. It runs a comparison from the dashboard, retests it, starts it again with port 8000 taken, runs a saved flow, and removes the browser to see the error.

- Start `LocalHostage` and keep its window open; closing it stops the dashboard. If port 8000 is taken it uses the next free one. A second start opens the dashboard that is already running.
- Runs are in `%USERPROFILE%\LocalHostage\runs`. The window and the History page show the path.
- Saved flows are read from `%USERPROFILE%\LocalHostage`, where "Save a flow" writes them. For the flows of a project, drag its folder onto `LocalHostage.exe`.
- With other arguments `LocalHostage.exe` is the command line tool, for example `LocalHostage.exe check --local ... --live ... --path /search`.
- It is not code-signed, so SmartScreen warns about it, and Smart App Control may block it. Windows x64 only. I tried the published 0.1.0 ZIP on a freshly installed Windows 11 in a virtual machine, not on Windows 10.

To publish a new ZIP: raise `__version__`, build, check, publish the ZIP and its `.sha256` as a GitHub release, and only then change `DOWNLOAD` in `showcase/build.py`. For the installer it is `INSTALLER`, which has to say who signed it or `unsigned_preview=True`.

### 0.2.0: a window of its own

This is the version in the source. The installer is published as an unsigned preview: [release v0.2.0](https://github.com/ShivanshDubeyONG/LocalHostage/releases/tag/v0.2.0), built from commit `3cc727c`. The package for the Microsoft Store holds the same program. The Store does not list it yet.

**Store package**

```
venv\Scripts\python packaging\windows\build_msix.py
```

Without options it writes a test package (`-dev.msix`) with a made-up identity. For the real one it takes the three identity values of Partner Center; they and the rest of the submission are in [`docs/store-submission.md`](docs/store-submission.md). `packaging/windows/store/install-dev.ps1` signs and installs the test package and refuses to run outside a virtual machine. The Store accepts one app per package, so it has no Start menu entry for "Save a flow": the window opens that from New check.

**Installer**

```
venv\Scripts\python packaging\windows\build_installer.py
venv\Scripts\python packaging\windows\check_installer.py dist\LocalHostage-0.2.0-windows-x64-setup-unsigned.exe
```

It installs the same files for the current user, without administrator rights, in `%LOCALAPPDATA%\Programs\LocalHostage`, and adds "LocalHostage" and "Save a flow (LocalHostage)" to the Start menu. LocalHostage then opens in a window instead of a browser tab. Runs and saved flows stay where they are (`%USERPROFILE%\LocalHostage`) when it is updated or uninstalled.

- The window is a small C# program (`packaging/windows/app`) around Microsoft Edge WebView2, which comes with Windows 11 and most Windows 10 PCs. If it is missing, the window says so, links to Microsoft's download and offers to use your browser.
- It starts the same dashboard as the command line, on 127.0.0.1 and the first free port from 8000. It shows that address only, runs no scripts, and opens other links in your default browser. Opening it again brings the open window to the front. Closing it ends what it started and nothing else.
- `check_installer.py` installs it, clicks through a comparison, evidence, export, retest, a saved flow and a restart, breaks it three ways, installs over it and uninstalls it. It uses a new, empty user folder on the same PC, which is not the same as a clean Windows. I also installed the published file by hand on a freshly installed Windows 11 in a virtual machine, as a user without administrator rights.
- `LOCALHOSTAGE_SIGN` holds the command that signs a file (see the top of `build_installer.py`). Without it the file name ends in `-unsigned`. With it, the build stops unless Windows trusts every signature and finds a timestamp.

## Public showcase

`showcase/` builds a small static site that plays back two recorded runs in the real result pages: a crash that only happens on live while both sides answer HTTP 200, and the passing retest after the fix. It is separate from the dashboard: no server, no forms, no scripts, and it cannot start a run.

```
pip install . && python showcase/build.py
```

This writes `showcase/dist`, which works on any static host and also opened from disk. For a Render Static Site the line above is the build command and `showcase/dist` is the publish directory. The build needs Python 3.11 or newer and no Chromium. I ran it on Windows with Python 3.11 and on Ubuntu with Python 3.14 and got the same files. It is live at https://localhostage.onrender.com/ and is rebuilt on every push to `main`.

Both runs come from the fixture in `showcase/app`, whose live side is the made-up address `trail-finder.example`. `python showcase/record.py` records them again (this needs Chromium and port 5173 free). The build stops if a page names any other site, holds a path of a machine, or links to something that is not published.

The three screenshots of "Your first check" are the published ZIP itself. `python showcase/first_check.py <the ZIP>` takes them again, on Windows. After a Store listing is public, its address goes in `STORE` in `showcase/build.py`.

## Development history

LocalHostage was first built task by task by a scripted loop (`run_loop.py`). The spec, the task list, the per-task reports and the loop's setup notes are in [`docs/development/`](docs/development/). They are kept as a record, not as current documentation.

Before a release I go through [`docs/release-checklist.md`](docs/release-checklist.md).

## License

MIT, see [LICENSE](LICENSE). The license file is included in the built wheel.
