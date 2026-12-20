# SETUP.md — how to run the loop (read once, then delete if you like)

This is the original setup note from when the repo was built by the loop. The kit files now live in `docs/development/` (CLAUDE.md stays at the root); `run_loop.py` reads them there.

## One-time setup
1. Install Python 3.11+ and Git. Install Claude Code and sign in (`claude` once, interactively).
2. Make a new folder for the project and copy ALL kit files into it (CLAUDE.md, PROJECT.md, PLAN.md, PROGRESS.md, SETUP.md, run_loop.py, .gitignore, prompts/planner.md).
3. In that folder:
   ```
   git init
   git add -A
   git commit -m "kit: spec, plan, loop script"
   git switch -c build
   ```
   Always run the loop on a branch so you can throw it away.
4. (Recommended) create a virtual environment: `python -m venv .venv`, then activate it. Run the loop from inside it so `pip install` stays in the venv.

## First run (watch it)
```
python run_loop.py --max-tasks 1
```
This does only P0-T1. Afterwards check: `git log`, `git diff HEAD~1 --stat`, PROGRESS.md, and that `localhostage --version` works.

## Normal use
```
python run_loop.py --max-tasks 3
```
Each task = planner call, executor call, the script runs the tests itself, commit only if tests pass and the task box is ticked. It stops at the end of each phase so you can review. Run it again to start the next phase.

Useful options: `--budget 2` (max USD per call), `--model sonnet`, `--no-planner` (skip the planner call), `--dry-run`, `--retries 3`.
Emergency stop: create an empty file named `STOP` next to run_loop.py, or press Ctrl-C.

## If something goes wrong
- `.loop/logs/` has the raw JSON of every Claude call.
- "permission_denials" printed: the agent tried a tool that is not in EXECUTOR_ALLOWED in run_loop.py. Add it, or run the task once interactively.
- Task fails twice: the script stops. Open Claude Code in the folder, read the last PROGRESS.md entry, fix or edit PLAN.md, run again.
- Bash rules in the allow list use the `Bash(command *)` pattern from the current Claude Code docs. If your version rejects them, run `claude --help` and the permissions docs and adjust.
- On Windows, Claude Code's Bash tool needs Git for Windows installed.

## Honest notes
- The loop script was tested here with a stand-in `claude` command (to check the plan/execute/gate/commit logic). It was NOT tested against a live Claude session, so the first run is the real test.
- Read the code the agent writes. You need to be able to explain every module in an interview.
