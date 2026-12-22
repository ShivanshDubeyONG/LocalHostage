"""The New check form: what people paste into it becomes full base URLs, or a message for the field that needs a change.

Only the dashboard form is this lenient. The CLI, CI and saved flows still ask for full URLs, and what comes out of here
goes through the same validator they use (quick_config).
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from localhostage.config import LOOPBACK_HOSTS, ConfigError
from localhostage.flow import FlowError
from localhostage.quick_check import DEFAULT_PATH, check_path, quick_config
from localhostage.replay import load_replay
from localhostage.run_label import kind
from localhostage.runs import RunsError, load_report

MIN_TIMEOUT_S, MAX_TIMEOUT_S, DEFAULT_TIMEOUT_S = 1.0, 300.0, 30.0
WEB = ("http", "https")
OTHER_SCHEMES = ("about", "blob", "chrome", "data", "file", "ftp", "javascript", "mailto", "ws", "wss")
# names that end like this are private to a machine or a network, so nobody can say whether they answer on https
PRIVATE_ENDINGS = ("arpa", "corp", "example", "home", "internal", "invalid", "lan", "local", "localhost", "test")
PUBLIC_LABEL = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")


class FormError(Exception):
    def __init__(self, fields: dict[str, str]) -> None:
        super().__init__("; ".join(fields.values()))
        self.fields = fields  # field name -> message


@dataclass
class CheckForm:
    local: str
    live: str
    path: str
    timeout: float


def parse_timeout(text: str) -> float:
    try:
        value = float(text or DEFAULT_TIMEOUT_S)
    except ValueError:
        raise ConfigError(f"Timeout must be a number of seconds, got {text!r}.") from None
    if not MIN_TIMEOUT_S <= value <= MAX_TIMEOUT_S:
        raise ConfigError(f"Timeout must be between {MIN_TIMEOUT_S:g} and {MAX_TIMEOUT_S:g} seconds.")
    return value


def _is_host(host: str) -> bool:
    """A name or address a browser could look up. Underscores are allowed: container names have them."""
    if host.startswith("["):
        try:
            return ipaddress.ip_address(host.strip("[]")).version == 6
        except ValueError:
            return False
    labels = host.removesuffix(".").split(".")
    if labels[-1].isdigit():  # browsers read a name that ends in a number as an IPv4 address
        try:
            return bool(ipaddress.IPv4Address(host))
        except ValueError:
            return False
    return len(host) <= 253 and all(
        0 < len(part) <= 63 and part[0] != "-" and part[-1] != "-" and all(c.isalnum() or c in "-_" for c in part) for part in labels)


def _is_public_name(host: str) -> bool:
    labels = host.split(".")
    return (len(labels) > 1 and all(PUBLIC_LABEL.fullmatch(part) for part in labels)
            and labels[-1] not in PRIVATE_ENDINGS and re.fullmatch(r"[a-z]{2,}|xn--[a-z0-9-]+", labels[-1]) is not None)


def normalize_target(text: str) -> str:
    """'http://localhost:5173' from 'localhost:5173', 'https://my-app.onrender.com' from 'my-app.onrender.com'.

    An address that already has http:// or https:// stays as it is. Anything that could be either is refused.
    """
    text = text.strip()
    if not text:
        raise ConfigError("Enter an address, like localhost:5173 or https://my-app.example.com.")
    if any(c.isspace() or not c.isprintable() for c in text):
        raise ConfigError("Remove the space inside this address.")
    given = re.match(r"([A-Za-z][A-Za-z0-9+.-]*)://", text)
    scheme, rest = (given[1].lower(), text[given.end():]) if given else ("", text)
    if not given and text.partition(":")[0].lower() in OTHER_SCHEMES and ":" in text:
        scheme = text.partition(":")[0].lower()  # javascript:, mailto: and the like have no slashes
    if scheme and scheme not in WEB:
        raise ConfigError(f"Only http:// and https:// addresses can be compared, not {scheme}:.")
    site = re.split(r"[/?#\\]", rest, maxsplit=1)[0]
    after = rest[len(site):]
    if "@" in site:
        raise ConfigError("Remove the user name and password from this address.")
    parts = re.fullmatch(r"(\[[^\]]*\]|[^:\[\]]*)(?::([0-9]{1,9}))?", site)
    if parts is None or not _is_host(parts[1]):
        raise ConfigError("This is not a valid address. Check the host name and the port.")
    if parts[2] is not None and not 0 < int(parts[2]) < 65536:
        raise ConfigError("The port must be between 1 and 65535.")
    if after not in ("", "/"):
        shown = after if len(after) <= 40 else after[:39] + "…"
        raise ConfigError(f"Move {shown} to the Route field. Only the site goes here.")
    if scheme:
        return text
    if parts[1].lower().strip("[]") in LOOPBACK_HOSTS:
        return f"http://{site.lower()}"
    if parts[2] is None and _is_public_name(site.lower()):
        return f"https://{site.lower()}"
    raise ConfigError(f"Add http:// or https:// in front. {site} could be either.")


def _route(text: str) -> str:
    try:
        return check_path(text or DEFAULT_PATH)
    except ConfigError:
        raise ConfigError("A route starts with a single / and has no spaces, like /search?q=rice.") from None


def read_check(values: dict[str, str]) -> CheckForm:
    """The submitted form, ready to run. Raises FormError with a message for every field that needs a change."""
    read: dict[str, Any] = {}
    wrong: dict[str, str] = {}
    for field, parse in (("local", normalize_target), ("live", normalize_target), ("path", _route), ("timeout", parse_timeout)):
        try:
            read[field] = parse(values.get(field, ""))
        except ConfigError as e:
            wrong[field] = str(e)
    if not wrong and read["local"].rstrip("/").lower() == read["live"].rstrip("/").lower():
        wrong["live"] = "This is the same address as Local, so there is nothing to compare."
    if wrong:
        raise FormError(wrong)
    try:
        cfg = quick_config(read["local"], read["live"], read["path"])
    except ValueError as e:  # urlparse refuses a few hosts by itself
        raise ConfigError(f"One of the addresses cannot be read: {e}.") from None
    return CheckForm(cfg.local_url, cfg.live_url, read["path"], read["timeout"])


def recorded_check(report: dict[str, Any]) -> CheckForm | None:
    """The targets and route of an earlier Quick Check, or None when the report cannot give them back exactly."""
    if kind(report) != "route":
        return None
    values = {"local": report["config"].get("local_url"), "live": report["config"].get("live_url"), "path": report["quick_check"]["path"]}
    if not all(isinstance(v, str) for v in values.values()):
        return None
    try:
        check = read_check(values)
    except (FormError, ConfigError):
        return None
    return check if (check.local, check.live, check.path) == tuple(values.values()) else None


def refill(run_dir: Path) -> dict[str, str] | None:
    """What the form held for an earlier Quick Check, with its timeout if the run saved one."""
    try:
        check = recorded_check(load_report(run_dir))
    except RunsError:
        return None
    if check is None:
        return None
    try:
        saved = load_replay(run_dir)
    except FlowError:
        saved = None
    timeout = saved[1] if saved and MIN_TIMEOUT_S <= saved[1] <= MAX_TIMEOUT_S else DEFAULT_TIMEOUT_S
    return {"local": check.local, "live": check.live, "path": check.path, "timeout": f"{timeout:g}"}
