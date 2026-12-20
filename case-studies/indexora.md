# Indexora: homepage, 21 Dec 2026

Indexora is my other app with a local copy and a Render deployment. Local ran with uvicorn on 127.0.0.1, from a separate virtual environment so the project folder was not changed. Raw reports stay outside the repo.

## Runs

| Route | Verdict | Exit | What LocalHostage reported |
|---|---|---|---|
| `/` (before the reporting change) | pass | 0 | No findings. Both sides 200, 9 requests each, no page or console errors. |
| `/` (after) | pass | 0 | The same results. Now headed "No findings on /" with "1 route checked · 0 interactions executed", and "Browser errors: none logged on either side." |

## What LocalHostage observed

The homepage loaded the same way on both sides:
- same status
- same number of requests
- no browser errors
- the static scan of the live page and its scripts ran with no findings

## What it missed

This was one route with no interactions. Nothing was typed or clicked, and no other route or API endpoint was opened, so this pass says nothing about them. Server-side behaviour that the homepage does not exercise is not covered.

## Next useful debugging action

Nothing is failing here. The useful next step is to save a flow for the interaction that matters most in Indexora's UI (`localhostage save-flow`, with the input, the submit and the text expected on both sides) and check that, so a pass covers more than the homepage.
