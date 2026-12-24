# Release checklist

Steps I follow before tagging a version. Nothing here is automated.

1. `python -m pytest -q` passes locally (full suite, Chromium installed).
2. The `tests` and `wheel smoke test` workflows are green on GitHub for the exact commit being tagged. A local run is not enough.
3. Build the wheel from a clean export of that commit, install it into a fresh venv outside the checkout and run `.github/scripts/smoke_installed.py` (it also runs `check --ci` from outside the checkout and checks exit codes 0, 1 and 2, and checks that the MIT `LICENSE` is in the wheel's `.dist-info/licenses/` with `License-Expression: MIT`, and runs `check --ci --retry-live-once` against local scripted servers: recovered, persistent and not retried). That part is fixtures only; real deploy validation of the startup retry is still pending.
4. Try Quick Check by hand against one real local/live pair and open the dashboard (`localhostage serve`).
5. Bump `__version__` in `src/localhostage/__init__.py`, and update the README where it names versions, commits or test counts.
6. `git status` is clean: no `runs/`, reports, screenshots, `replay.json` or config files with real URLs staged.
7. `LICENSE` (MIT, Shivansh Dubey, 2026) is unchanged, and any third-party file added since the last release keeps its own notice and is listed in the release notes.
8. Tag, push the tag, write release notes that say what is not built yet (README "Known limits").

For the Windows installer, also:

- `build_installer.py` with `LOCALHOSTAGE_SIGN` set prints `Valid` and `timestamped` for the setup and both programs, and the publisher is the expected one.
- `check_installer.py` passes on that exact file, and somebody installs it by hand on a Windows PC that never had LocalHostage, with Windows protections on. Write down what Windows asked.
- Publish the setup, its `.sha256` and the ZIP first. Then set `INSTALLER` in `showcase/build.py` (version, size, checksum, publisher) and check that the button on the live site starts the download.

## Open decisions

- License: decided. MIT, in `LICENSE`. No third-party code, fonts or images are vendored in the repo (the pages use system fonts, and the README screenshot is a redacted LocalHostage report).
- GitHub topics (proposed, not set): `developer-tools`, `debugging`, `deployment`, `playwright`, `python`, `cli`, `localhost`, `web-testing`.
