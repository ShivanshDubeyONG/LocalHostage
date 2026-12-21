# Post-deploy check with GitHub Actions

[`docs/examples/post-deploy.yml`](examples/post-deploy.yml) is a workflow you copy into your own app's repository. It compares one public route on a copy of your app started inside the runner with the deployed app, and fails the job if they differ.

## A hosted runner cannot reach your laptop's localhost

A GitHub-hosted runner is a separate machine. `http://localhost:3000` on your laptop does not exist for it. So the "local" side in this workflow is a copy of your app that the workflow starts inside the runner (the example uses `http://127.0.0.1:8000`), or any other baseline that the runner can reach over the network. Checking your own laptop against a deployment is what `localhostage check` does when you run it yourself.

## Use it

1. Copy the file to `.github/workflows/post-deploy.yml` in your app's repository.
2. Edit the two steps marked `EDIT`: the address your app listens on, and the commands that install and start it. The startup step is named `PLACEHOLDER (EDIT)`: it starts `python -m http.server` as a stand-in so the file has something to run; it is not your app.
3. Start it by hand: Actions, "post-deploy check", Run workflow, and give the deployed base URL and one route (default `/`).

It starts with `workflow_dispatch` only. It does not deploy anything, has no hook for any hosting provider, and uses no secrets. To run it after a deploy, call it from your own deploy system once the deploy is confirmed successful (for example with the GitHub API's workflow dispatch endpoint). I have not tested any provider's hook, so the example does not include one.

A saved flow works too: replace `--local ... --live ... --path ...` with `--config localhostage.yaml` (a flow with an assertion is a better check than one route). I have not tried that inside a runner; the saved-flow `--ci` path is only tested locally on fixtures.

## Exit codes and the summary

The compare step runs `localhostage check --ci`. It prints one JSON object (verdict, coverage, findings by check id and severity, no URLs or page text) and exits:

| Exit | Meaning |
| --- | --- |
| 0 | pass |
| 1 | findings that fail the check |
| 2 | blocked (a side could not be opened), incomplete, or invalid input |

The step saves stdout to `ci-out/summary.json` with a redirect and then ends with `exit "$code"`, so the job fails on 1 and 2. The upload step has `if: always()` so the summary is kept when the check failed, and it uploads only `ci-out/summary.json`. The run folder (screenshots, request bodies, the private `report.html`) is written to the runner's temp folder and is not uploaded. Do not pipe the command into `tee`: without `pipefail` the pipe would report the exit code of `tee`, which is 0.

## What is tested, and what is not

`tests/test_postdeploy_workflow.py` parses the example with PyYAML (the trigger, the exit-code handling, the single uploaded path) and runs the compare step's own shell code, with the runner's `bash -eo pipefail` flags, against local fixture servers: a pass exits 0, a live 500 exits 1, a closed live port exits 2, and invalid input exits 2. In each case the summary file exists and the step's exit code is the check's.

The install step is pinned to commit `8648a91` (full SHA in the file), which has `check --ci` and its handling of bad options. Not tested: a real run on GitHub, `actions/upload-artifact` itself, installing LocalHostage with `pip install git+...` in a runner, and starting a real app. The action versions (`checkout@v7`, `setup-python@v7`, `upload-artifact@v7`) are the ones this repository's own workflows already use; I did not check them against the Marketplace for this task. The pending acceptance item is a real post-deploy trial on an owned app.
