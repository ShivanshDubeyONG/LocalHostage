# CLAUDE.md — rules for LocalHostage

You are building **LocalHostage**, a local developer tool that compares a localhost run and a deployed run of the same user flow and reports where they diverge, with evidence. Read `docs/development/PROJECT.md` for the full spec. Read `docs/development/PLAN.md` for the task list.

The author is a 3rd-year CS student. The finished repo must look like a real, honest student project that works. Keep it simple and readable.

## How each run works
1. You are given ONE task id from `docs/development/PLAN.md`. Do only that task. Do not start the next one.
2. Read the task's "Done when" line. That is the definition of finished.
3. Write the code and the tests together.
4. Run the tests yourself (`python -m pytest -q`) and read the real output.
5. Only if "Done when" is actually met: change that task's `- [ ]` to `- [x]` in `docs/development/PLAN.md`.
6. Append a report to `docs/development/PROGRESS.md` (format below). Always, even if blocked.
7. Do NOT run `git commit` or `git push`. The loop script commits after it verifies the tests itself.
- Never delete files with rm; use Python (os.remove / shutil.rmtree) when a temp file or folder must be removed.

## Report format (append to docs/development/PROGRESS.md, max 12 lines)
```
## P1-T2 — <task title> — DONE | PARTIAL | BLOCKED
Changed: <files added/edited, one line>
Tests: <exact command + result, e.g. "python -m pytest -q: 14 passed">
Verified by: <what you actually ran or looked at, beyond unit tests>
Problems: <anything that failed, was skipped, or you are unsure about; "none" if none>
Next-risk: <one thing the next task could trip over>
```

## Do not hallucinate (most important section)
- Never claim a test passed unless you ran it and saw it pass. Paste real counts.
- Before using any library function you are not 100% sure about (Playwright, httpx, Jinja2, PyYAML), check it against the INSTALLED version: `python -c "import x; help(x.y)"`, `pip show`, or read the source in site-packages. Do not rely on memory of the API.
- Do not assume what Chromium prints for CORS errors, mixed content, or failed requests. Trigger the real situation with a fixture, look at what Playwright actually reports, then write the check against that.
- Do not invent features, benchmarks, numbers, or results in README or reports. If something is not built, the README says so.
- If a task is impossible as written (missing network, browser cannot install, API differs), mark the task BLOCKED or PARTIAL, explain precisely, and stop. Do not fake it, stub it silently, or weaken the test to pass.
- If the plan and reality disagree, say so in Problems. Do not quietly change the plan.

## Code style (3rd-year student who cares)
- Python 3.11+. Type hints on function signatures. Dataclasses for data.
- Small functions. One idea per module. No frameworks where the standard library does the job.
- Dependencies allowed: playwright, httpx, pyyaml, jinja2, pytest. Ask (BLOCKED) before adding another.
- Comments only where the reason is not obvious. No long docstrings, no emojis, no banner comments, no "AI-sounding" prose in code or README.
- Tests live in `tests/`. Every check and every parser gets a test. Browser tests are marked `@pytest.mark.browser`.
- Error messages are plain and tell the user what to fix.
- Keep each file under about 250 lines. Split if it grows.

## Attribution
- Never add Claude (or any AI tool) as a co-author or contributor. No `Co-Authored-By` trailers, no "Generated with Claude Code" lines in commits, PR text, README or file headers.

## Safety
- Stay inside this project folder.
- Never run `rm -rf`, `git push`, `git reset --hard`, `curl | sh`, or anything that touches files outside the repo.
- Never write secrets, tokens, or real credentials into files. Fixtures use fake data only.
- Use `main` for this project. Do not create another branch unless the author explicitly asks for one.

## Scope
- The loop ends after Phase P10. Do not build the recorder. The only GitHub Actions work allowed is the copyable post-deploy example and the smoke-test changes described in P8 and P9; never wire it into a real deployment. Styling work is limited to the P10 frontend pass the author asked for, following docs/development/design-reference.md.
