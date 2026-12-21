# Indexora, 21 Dec 2026

Indexora is my other app, with a local copy and a Render deployment. Raw reports, screenshots and configs stay outside the repo. The numbers below come from the shareable JSON summaries and the reports' finding text.

## Homepage

Local ran with uvicorn on 127.0.0.1, from a separate virtual environment so the project folder was not changed.

| Route | Verdict | Exit | What LocalHostage reported |
|---|---|---|---|
| `/` (before the reporting change) | pass | 0 | No findings. Both sides 200, 9 requests each, no page or console errors. |
| `/` (after) | pass | 0 | The same results. Now headed "No findings on /" with "1 route checked · 0 interactions executed", and "Browser errors: none logged on either side." |

This was one route with no interactions, so it said nothing about the rest of the UI.

## SIFT-100K evidence view: three runs

The flow is [`trials/indexora/benchmark-sift.flow.yaml`](../trials/indexora/benchmark-sift.flow.yaml). It is read-only and has 7 steps: open `/`, go to Benchmark Studio, select "SIFT-100K Verified Evidence", wait for a data cell in the results table, then check that the third cell of the first row contains " ms". A heading, an empty table or an HTTP 200 alone does not pass it.

| # | Baseline | Live | Verdict | Exit | Result |
|---|---|---|---|---|---|
| 1 | Indexora `2b9541c`, built in a GitHub runner | indexora.onrender.com | incomplete | 2 | Both sides stopped at step 6, with 1 page error and 1 console error each. |
| 2 | Indexora `f905606` (the fix), on my machine | indexora.onrender.com | fail | 1 | Local 7/7. Live stopped at step 6 with a JavaScript error. |
| 3 | Indexora `f905606`, built in a GitHub runner | indexora.onrender.com | pass | 0 | Both sides 7/7, no findings, no page or console errors. |

Runs 1 and 3 were the same hosted workflow, [`indexora-trial.yml`](../.github/workflows/indexora-trial.yml), started by hand with `workflow_dispatch`. Only the pinned Indexora commit changed between them. GitHub runs: [50766335167](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50766335167) (run 1) and [50775908502](https://github.com/ShivanshDubeyONG/LocalHostage/actions/runs/50775908502) (run 3). Each run uploaded only the JSON summary. Run 2 was a local `localhostage check` with the same flow and `--timeout 60`.

### Run 1: both sides failed

The results table never got a data row on either side. Both sides failed the same way, so there was no live-only finding, and the verdict was incomplete rather than fail. The summary carries counts but no error text. When I ran the same Indexora commit locally, the page threw `Cannot read properties of undefined (reading 'toFixed')`. The SIFT view read field names that the API's CSV rows did not have.

### Run 2: fixed local passed, live crashed despite HTTP 200

Fix `f905606` gives the view a typed contract. It shows "Unavailable" for a missing metric and keeps real zeros. With it as the baseline, local completed all 7 steps. Live stopped at step 6 after a 60 s wait, with two findings:

- medium `page_error_live`: "The live page throws a JavaScript error that local does not", first error `Cannot read properties of undefined (reading 'toFixed')`
- low `console_error_live`: the same TypeError, from the old bundle `index-Dkorv1C4.js`

All 10 live requests returned HTTP 200, including the document and `/api/benchmark/sift`. A status-code check alone would have called this deployment healthy.

### Run 3: the same hosted assertion passed after release

After `f905606` was pushed to Indexora's `main`, the live page's script changed from `index-Dkorv1C4.js` to `index-aEXt_6_j.js`, the content-hashed bundle name of the fixed build. The hosted workflow, now pinned to `f905606`, passed on both sides with the unchanged flow and selectors.

## What this does not show

- Which commit is live. Render posted no GitHub deployment or commit status for Indexora, and I had no other authorized way to read deploy metadata. So the live commit SHA is unverified. What was observed is that the live bundle name matches the fixed build and the live page now passes the flow.
- An automatic post-deploy check. The hosted workflow was dispatched by hand. No deploy hook started it.
- Correct values. The flow checks that one cell renders with a unit, not that every number matches the CSV.
- Anything outside this one flow: other tabs, inputs that write data, and server-side behaviour the view does not use.
