from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
DEFAULT_SLOW_MS = 5000


class ConfigError(Exception):
    pass


@dataclass
class FallbackSignal:
    kind: str  # "header" or "json_field"
    name: str  # header name or JSON field name
    value: str


@dataclass
class Config:
    local_url: str
    live_url: str
    flow: str
    expected_api_host: str | None = None
    live_is_remote: bool = False
    slow_ms: int = DEFAULT_SLOW_MS
    masks: list[str] = field(default_factory=list)
    fallback_signal: FallbackSignal | None = None


def is_loopback_url(url: str) -> bool:
    return urlparse(url).hostname in LOOPBACK_HOSTS


def _require_str(data: dict[str, Any], key: str) -> str:
    if key not in data or data[key] is None:
        raise ConfigError(f"'{key}' is missing. Add a line like `{key}: ...` to the config file.")
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{key}' must be a non-empty string, got {value!r}.")
    return value.strip()


def _check_url(key: str, url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ConfigError(
            f"'{key}' must be a full URL starting with http:// or https://, got {url!r}."
        )


def _optional_str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(f"'{key}' must be a string, got {value!r}.")
    return value.strip() or None


def _parse_slow_ms(data: dict[str, Any]) -> int:
    value = data.get("slow_ms", DEFAULT_SLOW_MS)
    # bool is a subclass of int, so `slow_ms: yes` would pass a plain isinstance(int) check
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"'slow_ms' must be a positive whole number of milliseconds, got {value!r}.")
    return value


def _parse_masks(data: dict[str, Any]) -> list[str]:
    value = data.get("masks")
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"'masks' must be a list of regex strings, got {value!r}.")
    for i, pattern in enumerate(value):
        if not isinstance(pattern, str):
            raise ConfigError(f"'masks' item {i} must be a string, got {pattern!r}.")
        try:
            re.compile(pattern)
        except re.error as e:
            raise ConfigError(f"'masks' item {i} is not a valid regex ({e}): {pattern!r}.") from e
    return list(value)


def _parse_fallback(data: dict[str, Any]) -> FallbackSignal | None:
    value = data.get("fallback_signal")
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConfigError("'fallback_signal' must be a mapping with `header` or `json_field` and `value`.")
    kinds = [k for k in ("header", "json_field") if k in value]
    if len(kinds) != 1:
        raise ConfigError("'fallback_signal' needs exactly one of `header` or `json_field`.")
    extra = set(value) - {"header", "json_field", "value"}
    if extra:
        raise ConfigError(
            f"'fallback_signal' has unknown keys: {sorted(extra)}. Allowed: header, json_field, value."
        )
    kind = kinds[0]
    name = value[kind]
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"'fallback_signal.{kind}' must be a non-empty string, got {name!r}.")
    if "value" not in value:
        raise ConfigError("'fallback_signal.value' is missing. Add `value: \"...\"`.")
    expected = value["value"]
    if not isinstance(expected, str):
        raise ConfigError(
            f"'fallback_signal.value' must be a string, got {expected!r}. Put quotes around it, like \"true\"."
        )
    return FallbackSignal(kind=kind, name=name.strip(), value=expected)


def _parse_remote(data: dict[str, Any], live_url: str) -> bool:
    value = data.get("live_is_remote")
    if value is None:
        return not is_loopback_url(live_url)
    if not isinstance(value, bool):
        raise ConfigError(f"'live_is_remote' must be true, false or null (auto-detect), got {value!r}.")
    return value


def parse_config(data: Any) -> Config:
    if not isinstance(data, dict):
        raise ConfigError(
            "The config file must be a YAML mapping of keys to values (local_url: ..., live_url: ...)."
        )
    local_url = _require_str(data, "local_url")
    live_url = _require_str(data, "live_url")
    flow = _require_str(data, "flow")
    _check_url("local_url", local_url)
    _check_url("live_url", live_url)
    return Config(
        local_url=local_url,
        live_url=live_url,
        flow=flow,
        expected_api_host=_optional_str(data, "expected_api_host"),
        live_is_remote=_parse_remote(data, live_url),
        slow_ms=_parse_slow_ms(data),
        masks=_parse_masks(data),
        fallback_signal=_parse_fallback(data),
    )


def config_from_dict(data: dict[str, Any]) -> Config:
    """Rebuild a Config from asdict(Config), as stored in report.json."""
    try:
        fallback = data.get("fallback_signal")
        return Config(
            local_url=data["local_url"],
            live_url=data["live_url"],
            flow=data["flow"],
            expected_api_host=data.get("expected_api_host"),
            live_is_remote=data["live_is_remote"],
            slow_ms=data["slow_ms"],
            masks=list(data.get("masks") or []),
            fallback_signal=FallbackSignal(**fallback) if fallback else None,
        )
    except (KeyError, TypeError, AttributeError) as e:
        raise ConfigError(f"The config stored in the report is incomplete or damaged ({e!r}).") from e


def load_config(path: str | Path) -> Config:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"Cannot read config file {path}: {e.strerror or e}. Check the path.") from e
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"{path} is not valid YAML: {e}") from e
    return parse_config(data)
