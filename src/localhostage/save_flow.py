"""`localhostage save-flow`: write a flow and config for one public interaction, without hand-written YAML.

The flow is: open a page, optionally type into an input and submit it, then expect a result
element (and optionally text inside it). Missing answers are asked for on a terminal;
in a script every answer must come from flags. Existing files are never overwritten.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

import yaml

from localhostage.config import ConfigError
from localhostage.flow import FlowError, parse_flow
from localhostage.packaged import is_packaged
from localhostage.quick_check import check_path, check_target
from localhostage.runs import RunsError, load_report

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
SUBMIT_CHOICES = ("click", "enter", "none")
EXAMPLE_CONFIG = "localhostage.example.yaml"  # ships with the project; the dashboard never offers it as a saved flow


@dataclass
class FlowAnswers:
    name: str
    local_url: str
    live_url: str
    path: str
    input_selector: str = ""
    input_value: str = ""
    submit: str = "none"  # click / enter / none
    button: str = ""
    result: str = ""
    expect: str = ""


def check_answers(a: FlowAnswers) -> FlowAnswers:
    if not NAME_RE.match(a.name):
        raise ConfigError(f"--name must be lowercase letters, digits, - or _ (up to 41), got {a.name!r}.")
    if f"localhostage.{a.name}.yaml" == EXAMPLE_CONFIG:
        raise ConfigError(f"--name {a.name} would be saved as {EXAMPLE_CONFIG}, the name of the shipped example. Pick another name.")
    a.local_url = check_target("--local", a.local_url)
    a.live_url = check_target("--live", a.live_url)
    a.path = check_path(a.path)
    if a.submit not in SUBMIT_CHOICES:
        raise ConfigError(f"--submit must be one of {', '.join(SUBMIT_CHOICES)}, got {a.submit!r}.")
    if bool(a.input_selector) != bool(a.input_value):
        raise ConfigError("--input and --value go together: the field to type into and what to type.")
    if a.submit == "click" and not a.button:
        raise ConfigError("--submit click needs --button, the selector of the button to click.")
    if a.submit == "enter" and not a.input_selector:
        raise ConfigError("--submit enter presses Enter in the input, so it needs --input and --value.")
    if not a.result:
        raise ConfigError("--result is required: the selector of the element that shows the result.")
    return a


def flow_data(a: FlowAnswers) -> dict:
    steps: list[dict] = [{"goto": a.path}]
    if a.input_selector:
        steps.append({"fill": {"selector": a.input_selector, "value": a.input_value}})
    if a.submit == "click":
        steps.append({"click": a.button})
    elif a.submit == "enter":
        steps.append({"press": {"selector": a.input_selector, "key": "Enter"}})
    if a.expect:
        steps.append({"expect_text": {"selector": a.result, "text": a.expect}})
    else:
        steps.append({"wait_for": a.result})
    return {"name": a.name, "steps": steps}


def describe(a: FlowAnswers) -> str:
    parts = [f"open {a.path}"]
    if a.input_selector:
        parts.append(f"type {a.input_value!r} into {a.input_selector}")
    if a.submit == "click":
        parts.append(f"click {a.button}")
    elif a.submit == "enter":
        parts.append("press Enter")
    parts.append(f"expect {a.result} to contain {a.expect!r}" if a.expect else f"wait for {a.result}")
    return ", ".join(parts)


def flow_text(a: FlowAnswers, today: date) -> str:
    data = flow_data(a)
    parse_flow(data)  # the file must load with the normal flow parser
    header = f"# Saved by `localhostage save-flow` on {today.isoformat()}.\n# Steps: {describe(a)}.\n"
    return header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def config_text(a: FlowAnswers, flow_file: str) -> str:
    data = {"local_url": a.local_url, "live_url": a.live_url, "flow": flow_file}
    return "# Saved by `localhostage save-flow`.\n" + yaml.safe_dump(data, sort_keys=False)


def defaults_from_run(run_dir: str) -> dict[str, str]:
    """local_url, live_url and path from a Quick Check run, so they need not be typed again."""
    report = load_report(run_dir)
    quick = report.get("quick_check")
    if not isinstance(quick, dict):
        raise RunsError(f"{run_dir} is not a Quick Check run; give --local, --live and --path instead.")
    cfg = report.get("config", {})
    return {"local_url": cfg.get("local_url", ""), "live_url": cfg.get("live_url", ""), "path": quick.get("path", "/")}


def write_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:  # "x" refuses to overwrite
        f.write(text)


def config_path_for(name: str, folder: Path) -> Path:
    default = folder / "localhostage.yaml"
    return default if not default.exists() else folder / f"localhostage.{name}.yaml"


Ask = Callable[[str], str]


def fill_missing(values: dict[str, str], interactive: bool, ask: Ask) -> dict[str, str]:
    """Ask for each missing answer on a terminal; without one, list the missing flags."""
    prompts = [
        ("name", "Name for this check (like search)", True),
        ("local_url", "Local base URL (like http://localhost:5173)", True),
        ("live_url", "Live base URL", True),
        ("path", "Page to open (like /search)", True),
        ("input_selector", "Input to type into, as a CSS selector (empty for none)", False),
        ("input_value", "Text to type", False),
        ("submit", "Then: click a button, press enter, or none", False),
        ("button", "Button to click, as a CSS selector", False),
        ("result", "Element that shows the result, as a CSS selector", True),
        ("expect", "Text the result must contain (empty to only wait for it)", False),
    ]
    missing_required = [k for k, _, required in prompts if required and not values.get(k)]
    if not missing_required:
        return values  # everything needed came as flags: never stop to ask about the optional parts
    if not interactive:
        if missing_required:
            flags = ", ".join("--" + k.replace("_url", "").replace("input_selector", "input") for k in missing_required)
            raise ConfigError(f"Missing {flags}. Give them as flags, or run save-flow in a terminal to be asked.")
        return values
    for key, text, _ in prompts:
        if values.get(key) or (key == "input_value" and not values.get("input_selector")):
            continue
        if key == "button" and values.get("submit") != "click":
            continue
        if key == "submit" and not values.get("input_selector"):
            values[key] = values.get(key) or "none"
            continue
        values[key] = ask(f"{text}: ").strip()
    return values


def to_answers(values: dict[str, str]) -> FlowAnswers:
    fields = FlowAnswers.__dataclass_fields__
    answers = FlowAnswers(**{k: values.get(k) or "" for k in fields if k != "submit"})
    answers.submit = values.get("submit") or "none"
    return check_answers(answers)


def save(answers: FlowAnswers, folder: Path, today: date) -> tuple[Path, Path]:
    flow_file = Path("flows") / f"{answers.name}.flow.yaml"
    config_file = config_path_for(answers.name, folder)
    for path in (folder / flow_file, config_file):
        if path.exists():  # check both before writing either, so nothing is half saved
            raise FileExistsError(0, "exists", str(path))
    write_new(folder / flow_file, flow_text(answers, today))
    write_new(config_file, config_text(answers, flow_file.as_posix()))
    return folder / flow_file, config_file


def run_save_flow(values: dict[str, str], from_run: str | None, folder: str = ".",
                  interactive: bool | None = None, ask: Ask = input) -> int:
    try:
        if from_run:
            values = {**defaults_from_run(from_run), **{k: v for k, v in values.items() if v}}
        if interactive is None:
            interactive = sys.stdin.isatty()
        answers = to_answers(fill_missing(values, interactive, ask))
        flow_file, config_file = save(answers, Path(folder), date.today())
    except FileExistsError as e:
        print(f"error: {e.filename} already exists; pick another --name or move the old file.", file=sys.stderr)
        return 2
    except EOFError:
        print("error: Input ended before every question was answered. Give the missing values as flags.", file=sys.stderr)
        return 2
    except (ConfigError, FlowError, RunsError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"Wrote {flow_file}: {describe(answers)}.")
    print(f"Wrote {config_file}.")
    if is_packaged():
        print("\nIt is in the dashboard now, on New check under Saved flows. Reload the page if it is open.")
        return 0
    print(f"\nRun it on both sides:   localhostage check --config {config_file}")
    print("After deploying a fix:  localhostage retest")
    return 0
