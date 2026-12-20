from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

# step name -> keys of the mapping form; None means the value is a single string
STEP_FIELDS: dict[str, tuple[str, ...] | None] = {
    "goto": None,
    "fill": ("selector", "value"),
    "click": None,
    "wait_for": None,
    "capture": ("name", "selector"),
    "press": ("selector", "key"),
    "expect_text": ("selector", "text"),  # fails the step unless the element contains the text
}
DEFAULT_VARIANT = "default"
_PLACEHOLDER = re.compile(r"\$\{([^}]*)\}")


class FlowError(Exception):
    pass


@dataclass
class Step:
    kind: str
    args: dict[str, str]


@dataclass
class Variant:
    name: str
    values: dict[str, str] = field(default_factory=dict)


@dataclass
class Flow:
    name: str
    steps: list[Step]
    variants: list[Variant]


def _str_field(where: str, value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value
    hint = " Put quotes around it." if isinstance(value, (bool, int, float)) else ""
    raise FlowError(f"{where} must be a non-empty string, got {value!r}.{hint}")


def _parse_step(index: int, raw: Any) -> Step:
    where = f"steps item {index}"
    if not isinstance(raw, dict) or len(raw) != 1:
        raise FlowError(
            f"{where} must be a mapping with exactly one step name, like `- click: \"#ask\"`, got {raw!r}."
        )
    ((kind, body),) = raw.items()
    if kind not in STEP_FIELDS:
        raise FlowError(f"{where}: unknown step '{kind}'. Valid steps: {', '.join(STEP_FIELDS)}.")
    where = f"{where} ({kind})"
    keys = STEP_FIELDS[kind]
    if keys is None:
        return Step(kind, {"value": _str_field(where, body)})
    if not isinstance(body, dict):
        raise FlowError(f"{where} must be a mapping with {', '.join(keys)}, got {body!r}.")
    missing = [k for k in keys if k not in body]
    if missing:
        raise FlowError(f"{where} is missing {', '.join(missing)}.")
    extra = sorted(set(body) - set(keys))
    if extra:
        raise FlowError(f"{where} has unknown keys: {extra}. Allowed: {', '.join(keys)}.")
    return Step(kind, {k: _str_field(f"{where} '{k}'", body[k]) for k in keys})


def _parse_variant(index: int, raw: Any) -> Variant:
    where = f"variants item {index}"
    if not isinstance(raw, dict):
        raise FlowError(f"{where} must be a mapping with `name` and `values`, got {raw!r}.")
    extra = sorted(set(raw) - {"name", "values"})
    if extra:
        raise FlowError(f"{where} has unknown keys: {extra}. Allowed: name, values.")
    name = _str_field(f"{where} 'name'", raw.get("name"))
    values = raw.get("values", {})
    if not isinstance(values, dict):
        raise FlowError(f"{where} 'values' must be a mapping of names to strings, got {values!r}.")
    clean = {}
    for key, val in values.items():
        if not isinstance(key, str):
            raise FlowError(f"{where} 'values' key {key!r} must be a string.")
        clean[key] = _str_field(f"{where} value '{key}'", val)
    return Variant(name, clean)


def _substitute(text: str, variant: Variant) -> str:
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in variant.values:
            raise FlowError(
                f"A step uses ${{{key}}} but variant '{variant.name}' has no value for '{key}'. "
                "Add it under `values:` or remove the placeholder."
            )
        return variant.values[key]

    return _PLACEHOLDER.sub(repl, text)


def expand_steps(flow: Flow, variant: Variant) -> list[Step]:
    return [replace(s, args={k: _substitute(v, variant) for k, v in s.args.items()}) for s in flow.steps]


def parse_flow(data: Any) -> Flow:
    if not isinstance(data, dict):
        raise FlowError("The flow file must be a YAML mapping with `name` and `steps`.")
    name = _str_field("'name'", data["name"]) if "name" in data else "flow"
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise FlowError("'steps' must be a non-empty list. Add lines like `- goto: /`.")
    steps = [_parse_step(i, s) for i, s in enumerate(raw_steps)]
    raw_variants = data.get("variants")
    if raw_variants is None:
        variants = [Variant(DEFAULT_VARIANT)]
    elif not isinstance(raw_variants, list) or not raw_variants:
        raise FlowError("'variants' must be a non-empty list, or left out to run the flow once.")
    else:
        variants = [_parse_variant(i, v) for i, v in enumerate(raw_variants)]
        names = [v.name for v in variants]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise FlowError(f"'variants' names must be unique, repeated: {dupes}.")
    flow = Flow(name, steps, variants)
    for v in variants:  # a ${name} with no value fails at load time, not mid-run
        expand_steps(flow, v)
    return flow


def load_flow(path: str | Path) -> Flow:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise FlowError(f"Cannot read flow file {path}: {e.strerror or e}. Check the path.") from e
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise FlowError(f"{path} is not valid YAML (a ${{name}} inside {{...}} needs quotes): {e}") from e
    return parse_flow(data)
