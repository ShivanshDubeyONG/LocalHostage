# StayGrid: homepage and hotel search, 21 Dec 2026

StayGrid is my Django hotel-search app. Local ran with `manage.py runserver` on 127.0.0.1; live is the Render deployment. All runs were Quick Checks (one `goto`, no clicks or typing). Raw reports, screenshots and the exact search inputs are kept outside the repo. Below, the search query is written as `location=<city>&check_in=<date>&check_out=<date>&guests=<n>`.

## Runs

| Route | Verdict | Exit | What LocalHostage reported |
|---|---|---|---|
| `/` (dashboard run 20261221-041509, before this change) | pass | 0 | No findings. The page error below was only in a collapsed per-side list near the bottom of the report and on the dashboard's Steps tab; the headline, the CLI output and the overview did not mention it. |
| `/` (two reruns: before and after the reporting change) | pass | 0 | No findings. Both sides 200 (local 18 requests, live 16, all 200). Now headed "No findings on /", "1 route checked · 0 interactions executed", with the page error listed as seen on both sides. |
| `/hotels/?location=<city>&...` (two reruns: before and after) | fail | 1 | High `document_http_error`: local 200, live 500. Live made 1 request and stopped. The static scan was skipped because the live page was a 500. |

The exit codes were the same before and after the reporting change.

## Browser errors that were actually recorded

- **Page error, both sides, on `/` and on local `/hotels/`:** `Identifier 'STAYGRID_PLACES' has already been declared`.
  - LocalHostage stores only the message.
  - A separate Playwright probe of `/` saw the error name `SyntaxError` with an empty stack, on both sides.
- **Console error, live only, on `/hotels/`:** `Failed to load resource: the server responded with a status of 500 ()`.
  - This is Chromium logging the 500 document itself.
- **No comparison on `/hotels/`:** the local page error there is marked "cannot be compared", because live stopped at the 500 and never ran the page's scripts.

### What the shared page error means

The error matches on both sides, so it is not a local/live difference, and it is right that it does not fail the run.

It is still a real error:
- In StayGrid's source, `const STAYGRID_PLACES` is declared in both `static/js/destinations.js` and `static/js/search.js`. When both scripts load on one page, the second one throws while it is being parsed.
- In the probe, the functions defined in `destinations.js` (`createDestinationAutocomplete`, `highlight`) were undefined on both sides, while `STAYGRID_PLACES` existed. So `destinations.js` did not run on either side.

I did not check whether this breaks anything a user can see. `search.js` has its own code that uses the same list. Removing the duplicate declaration is a likely fix, but it was not made or tested.

## What LocalHostage missed or cannot see

- **The cause of the live 500.** LocalHostage sees only the browser side. The response had no `x-request-id` header, so the only way to find it in the logs is the UTC time in the finding (the last run's live request was at 2026-12-20 23:03:12 UTC). Render's logs were not read for this run. The cause is unknown.
- **Shared errors, before this change.** The `/` pass headline, CLI output and dashboard overview did not mention the page error; you had to open a collapsed list to find it. That is what this change fixes: errors are now listed on every run, marked both / local only / live only.
- **Coverage.** Each run covered one route and no interactions. The autocomplete, the search form, booking and login were outside these runs.

## Next useful debugging actions

1. In Render's log for the StayGrid service, find the `/hotels/` request at the time in the finding, and read the traceback.
2. Separately from the 500, decide which of the two scripts should own `STAYGRID_PLACES`, remove the other declaration, and check the autocomplete by hand on local first.
3. Once the 500 is understood, `localhostage retest` the failing run. It is called fixed only if live returns 2xx at the same step and URL.
