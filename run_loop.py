#!/usr/bin/env python3
"""Plan -> execute -> verify loop for LocalHostage.

For each unchecked task in docs/development/PLAN.md:
  1. planner call  : fresh read-only Claude session writes the next prompt
  2. executor call : fresh Claude session does the task, appends to PROGRESS.md
  3. gate          : THIS script runs the tests itself (it does not trust the report)
  4. commit        : only if the tests pass and the task box got ticked

State lives in files (PLAN.md, PROGRESS.md, git), not in chat history.
Stops at the end of the current phase, after --max-tasks, on repeated failure,
or when a file called STOP exists next to this script.

Usage:  python run_loop.py --max-tasks 1
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEV_DOCS = ROOT / "docs" / "development"  # the build docs moved here after the loop finished
PLAN = DEV_DOCS / "PLAN.md"
PROGRESS = DEV_DOCS / "PROGRESS.md"
PLANNER_PROMPT = DEV_DOCS / "planner.md"
LOG_DIR = ROOT / ".loop" / "logs"

TASK_RE = re.compile(r"^- \[([ x])\] (P(\d+)-T\d+)\s*[—-]\s*(.*)$")

# Tools the coding agent may use without asking. Everything else is denied in
# headless mode. If you see permission_denials in the log, add the tool here.
EXECUTOR_ALLOWED = [
    "Read", "Edit", "Write", "Glob", "Grep",
    "Bash(python *)", "Bash(python3 *)", "Bash(py *)", "Bash(pip *)",
    "Bash(venv/Scripts/python*)", "Bash(venv/Scripts/pip*)", "Bash(venv/Scripts/pytest*)",
    "Bash(.fv/Scripts/*)", "Bash(./.fv/Scripts/*)", "Bash(.fv\\Scripts\\*)",
    "Bash(venv/Scripts/localhostage*)", "Bash(./venv/Scripts/*)",
    "Bash(venv\\Scripts\\python*)", "Bash(venv\\Scripts\\pip*)",
    "Bash(.venv/Scripts/python*)", "Bash(.venv/bin/python*)", "Bash(venv/bin/python*)",
    "Bash(pytest *)", "Bash(localhostage *)", "Bash(playwright *)",
    "Bash(git status*)", "Bash(git diff*)", "Bash(git log*)",
    "Bash(ls *)", "Bash(mkdir *)", "Bash(cat *)",
]
EXECUTOR_DENIED = [
    "Bash(rm *)", "Bash(git push*)", "Bash(git commit*)", "Bash(git reset*)",
    "Bash(git checkout*)", "Bash(curl *)", "Bash(wget *)",
]


def read_tasks():
    tasks = []
    for line in PLAN.read_text(encoding="utf-8").splitlines():
        m = TASK_RE.match(line)
        if m:
            tasks.append({"done": m.group(1) == "x", "id": m.group(2),
                          "phase": int(m.group(3)), "title": m.group(4).strip()})
    return tasks


def next_task():
    for t in read_tasks():
        if not t["done"]:
            return t
    return None


def is_done(task_id):
    return any(t["id"] == task_id and t["done"] for t in read_tasks())


def untick(task_id):
    text = PLAN.read_text(encoding="utf-8")
    new = re.sub(rf"^- \[x\] ({task_id}\b)", r"- [ ] \1", text, flags=re.M)
    PLAN.write_text(new, encoding="utf-8")


def note(line):
    with PROGRESS.open("a", encoding="utf-8") as f:
        f.write(f"\n{line}\n")


def claude(prompt, extra, log_name, claude_bin):
    """One headless Claude Code call. Prompt goes in via stdin (safe for long text)."""
    cmd = [claude_bin, "-p", "--output-format", "json", *extra]
    p = subprocess.run(cmd, input=prompt, cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    (LOG_DIR / f"{log_name}.json").write_text(
        p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else ""), encoding="utf-8")
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        data = None
    if p.returncode != 0 or not data or data.get("is_error"):
        reason = (data or {}).get("result") or p.stderr.strip() or "no output"
        return None, f"claude call failed: {reason[:300]}"
    return data, None


def run_tests(test_cmd):
    p = subprocess.run(test_cmd, shell=True, cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8")
    tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-6:])
    return p.returncode == 0, tail


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--max-tasks", type=int, default=3)
    ap.add_argument("--max-turns", type=int, default=40, help="agent turns per executor call")
    ap.add_argument("--budget", type=float, default=None,
                    help="max USD per Claude call (passed as --max-budget-usd)")
    ap.add_argument("--model", default=None, help="optional model alias/name for both calls")
    ap.add_argument("--test-cmd", default="python -m pytest -q")
    ap.add_argument("--retries", type=int, default=2, help="attempts per task before stopping")
    ap.add_argument("--all-phases", action="store_true",
                    help="do not pause at phase boundaries (hands-off mode)")
    ap.add_argument("--push", action="store_true",
                    help="git push the current branch after every commit")
    ap.add_argument("--fail-wait", type=float, default=0,
                    help="minutes to sleep after a failed Claude call (rate limits, network)")
    ap.add_argument("--no-planner", action="store_true",
                    help="skip the planner call; send a plain 'do task X' prompt")
    ap.add_argument("--dry-run", action="store_true", help="show what would run, call nothing")
    ap.add_argument("--claude-bin", default=None)
    args = ap.parse_args()

    claude_bin = args.claude_bin or shutil.which("claude")
    if not claude_bin and not args.dry_run:
        sys.exit("Could not find the 'claude' command. Install Claude Code and sign in first.")
    if git("rev-parse", "--is-inside-work-tree").returncode != 0 and not args.dry_run:
        sys.exit("This folder is not a git repo. Run: git init && git add -A && git commit -m 'kit'")

    common = []
    if args.model:
        common += ["--model", args.model]
    if args.budget:
        common += ["--max-budget-usd", str(args.budget)]

    start = next_task()
    if start is None:
        print("All tasks are already ticked in PLAN.md. Nothing to do.")
        return 0
    phase = start["phase"]
    done_count = 0
    attempts = {}
    step = 0

    while done_count < args.max_tasks:
        if (ROOT / "STOP").exists():
            print("STOP file found. Stopping.")
            return 0
        task = next_task()
        if task is None:
            print("Plan finished. Review the repo, then do the frontend design yourself.")
            return 0
        if task["phase"] != phase and not args.all_phases:
            print(f"Phase {phase} complete. Review the code and PROGRESS.md, then run again "
                  f"to start phase {task['phase']}.")
            return 0
        tid = task["id"]
        attempts[tid] = attempts.get(tid, 0) + 1
        if attempts[tid] > args.retries:
            print(f"{tid} failed {args.retries} times. Stopping so you can look. See {LOG_DIR}")
            return 1
        step += 1
        print(f"\n=== {tid}: {task['title']}  (attempt {attempts[tid]}) ===")
        if args.dry_run:
            print("dry run: would plan, execute, run tests, commit.")
            return 0

        # 1. planner
        if args.no_planner:
            prompt = (f"Do task {tid} from docs/development/PLAN.md, and only that task. Follow CLAUDE.md. "
                      f"Tick the box only if its 'Done when' is met, then append your report "
                      f"to docs/development/PROGRESS.md.")
        else:
            planner_in = (PLANNER_PROMPT.read_text(encoding="utf-8")
                          + f"\n\nTARGET TASK ID: {tid}\n")
            data, err = claude(planner_in, [*common, "--tools", "Read,Grep,Glob",
                               "--allowedTools", "Read,Grep,Glob", "--max-turns", "10"],
                               f"{step:02d}-{tid}-planner", claude_bin)
            if err:
                print("planner:", err)
                note(f"GATE {tid}: planner call failed ({err[:120]})")
                if args.fail_wait:
                    print(f"sleeping {args.fail_wait} min before retrying")
                    time.sleep(args.fail_wait * 60)
                continue
            prompt = data["result"].strip()
            print("planner wrote a prompt (%d words)" % len(prompt.split()))

        # 2. executor
        data, err = claude(prompt, [*common, "--permission-mode", "acceptEdits",
                           "--allowedTools", *EXECUTOR_ALLOWED,
                           "--disallowedTools", *EXECUTOR_DENIED,
                           "--max-turns", str(args.max_turns)],
                           f"{step:02d}-{tid}-executor", claude_bin)
        if err:
            print("executor:", err)
            note(f"GATE {tid}: executor call failed ({err[:120]})")
            if args.fail_wait:
                print(f"sleeping {args.fail_wait} min before retrying")
                time.sleep(args.fail_wait * 60)
            continue
        denials = len(data.get("permission_denials") or [])
        cost = data.get("total_cost_usd")
        print(f"executor finished. cost=${cost} permission_denials={denials}")
        if denials:
            print("  some tool calls were denied; check the log and EXECUTOR_ALLOWED in run_loop.py")

        # 3. gate: the script runs the tests itself
        ok, tail = run_tests(args.test_cmd)
        ticked = is_done(tid)
        print("tests:", "PASS" if ok else "FAIL", "| task ticked:", ticked)
        if not ok:
            print(tail)
        if ticked and not ok:
            untick(tid)
            ticked = False
        note(f"GATE {tid}: tests {'pass' if ok else 'FAIL'}, ticked={ticked}, "
             f"denials={denials}, cost={cost}" + ("" if ok else f"\n```\n{tail}\n```"))

        # 4. commit only when verified
        if ok and ticked:
            git("add", "-A")
            c = git("commit", "-m", f"{tid}: {task['title']}")
            print("committed" if c.returncode == 0 else "commit: " + c.stdout.strip()[:200])
            if c.returncode == 0 and args.push:
                pr = git("push", "-u", "origin", "HEAD")
                print("pushed" if pr.returncode == 0 else "push failed: " + pr.stderr.strip()[:200])
            done_count += 1
    print(f"\nDone {done_count} task(s). Review `git log` and PROGRESS.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
