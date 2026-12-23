"""What a localhost mention in a deployed script is evidence of.

A script can name localhost without ever calling it. Swagger UI asks whether a URL contains "localhost"; axios and
React Router parse paths against "http://localhost"; Supabase ships a default of "http://localhost:9999" that its caller
replaces. Only a loopback URL that the script requests, builds request addresses from, or stores under a name such as
baseURL is called an endpoint. Which file it is in, or which host served the file, does not matter.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ENDPOINT, UNCLEAR, MENTION = "endpoint", "unclear", "mention"
SNIPPET_RADIUS = 40
CONTEXT = 300

HOST = r"(?:localhost|127\.0\.0\.1)"
LOCAL_RE = re.compile(r"(?<![\w-])(localhost|127\.0\.0\.1)(?![\w-])")
OPENING = re.compile(r"\\?(?P<quote>[\"'`])(?P<scheme>(?:(?:https?|wss?):)?//)?$")
ADDRESS = re.compile(r"(?P<port>:\d*)?(?P<path>[/?#$].*)?", re.S)
ASKS = r"(?:indexOf|lastIndexOf|includes|startsWith|endsWith|search|match|test|has|split|replace|replaceAll|localeCompare)"
ASKED_BEFORE = re.compile(rf"(?:[=!]==?|\bcase|\b{ASKS}\()\s*$")
ASKED_AFTER = re.compile(rf"\s*(?:[=!]==?|\.{ASKS}\()")
ASKED_LIST = re.compile(r"(?:\s*,\s*[\"'`][^\"'`]*[\"'`])*\s*\]\s*\??\.(?:includes|indexOf|some|every|find|filter)\(")
LOCAL_TEST = re.compile(rf"[=!]==?\s*[\"'`]{HOST}|[\"'`]{HOST}[\"'`]\s*[=!]==?|{ASKS}\(\s*[\"'`]?[^\"'`;]*{HOST}|{HOST}[^/\n]*/\w*\.test\(")
BLOCK_COMMENT = re.compile(r"(?:^|[\s;{},(])/\*(?!.*\*/)", re.S)
CALLS = r"(?:\b(?:fetch|axios|ajax|request|Request|WebSocket|EventSource|sendBeacon|importScripts|io)|\.(?:get|post|put|patch|delete|head|connect))\("
REQUESTED = re.compile(rf"{CALLS}\s*(?:\{{[^{{}}]*\burl\s*:\s*)?$|\.open\(\s*[\"'`][A-Za-z]+[\"'`]\s*,\s*$")
KEYED = re.compile(r"(?:^|[{,\n]|\*/)\s*(?:\\?[\"'`])?(?P<name>[\w$-]+)(?:\\?[\"'`])?\s*:\s*$")  # not the ':' of a ? b : c
ASSIGNED = re.compile(r"(?P<name>[\w$\]]+)\s*=\s*$")
FALLBACK = re.compile(r"(?P<left>.*?)\s*(?:\|\||\?\?)\s*$", re.S)
# a build writes the value of a public variable into the script, so one that is still read by name was not set
NOTHING = re.compile(r"(?:\bvoid 0|\bundefined|\bnull|\bfalse|!1|\"\"|''|\.env\.(?:VITE|NEXT_PUBLIC|REACT_APP)_\w+)\)?$")
BUILT_ENV = re.compile(r"\{(?P<values>[^{}]*)\}\)?\.(?P<name>\w+)$")  # {MODE:"production"}.VITE_API_URL in a Vite build
SHOWN = {"placeholder", "title", "label", "alt", "description", "example", "children", "content", "text", "message", "hint", "helperText"}
API_NAME = r"(?:\w*(?:api|backend|server|endpoint|graphql|gateway)\w*|base_?ur[li]|uri)"


@dataclass
class LocalRef:
    file: str  # bundle url
    host: str  # "localhost" or "127.0.0.1"
    snippet: str
    use: str  # endpoint, unclear or mention


def names_address(snippet: str) -> bool:
    """A quoted piece of a script has a localhost URL or a host with a port in it, not only the word."""
    return bool(re.search(rf"//{HOST}|{HOST}:", snippet))


def _is_comment(before: str) -> bool:
    line = before.rsplit("\n", 1)[-1]
    return bool(re.search(r"(?:^|\s)//", line) or line.lstrip().startswith("*") or BLOCK_COMMENT.search(before))


def _never_set(left: str) -> bool:
    """The value before || is known to be empty, so the localhost URL after it is the one that is used."""
    env = BUILT_ENV.search(left)
    return bool(NOTHING.search(left)) or (env is not None and not re.search(rf"\b{env['name']}\b", env["values"]))


def _starts_requests(name: str, text: str) -> bool:
    """The script puts this variable at the front of the addresses it asks for: fetch(name + "/x"), `${name}/x`, baseURL: name."""
    name = rf"(?<![\w$]){re.escape(name)}(?![\w$])"
    return bool(re.search(rf"{CALLS}\s*{name}|\.concat\(\s*{name}|`\$\{{\s*{name}\s*\}}|{name}\s*\+\s*[\"'`]/|\b(?i:{API_NAME})\s*:\s*{name}", text))


def _stored(before: str, text: str, whole: bool) -> str:
    """How the string is used, from the code in front of it. `whole` is False for a bare http://localhost."""
    if REQUESTED.search(before):
        return ENDPOINT
    key = KEYED.search(before)
    if key:
        if key["name"] in SHOWN:
            return MENTION
        return ENDPOINT if re.fullmatch(API_NAME, key["name"], re.I) else UNCLEAR
    var = ASSIGNED.search(before)
    if var:
        named = whole or re.fullmatch(API_NAME, var["name"], re.I)
        return ENDPOINT if named and _starts_requests(var["name"], text) else UNCLEAR
    fallback = FALLBACK.search(before)
    return ENDPOINT if fallback and _never_set(fallback["left"]) else UNCLEAR


def use_of(text: str, start: int, end: int) -> str:
    """What the loopback host at text[start:end] is used for."""
    opening = OPENING.search(text, max(0, start - CONTEXT), start)
    if opening is None:
        return MENTION  # in the middle of a sentence, a comment or a pattern
    close = re.compile(rf"\\?{opening['quote']}").search(text, end, end + CONTEXT)
    rest = text[end:close.start()] if close else text[end:end + CONTEXT]
    address = ADDRESS.fullmatch(rest)
    if address is None or re.search(r"\s", re.sub(r"\$\{[^}]*\}", "", rest)):
        return MENTION
    before, after = text[max(0, start - CONTEXT):opening.start()], text[close.end():close.end() + CONTEXT] if close else ""
    if _is_comment(before) or ASKED_BEFORE.search(before) or ASKED_AFTER.match(after) or ASKED_LIST.match(after):
        return MENTION
    if not opening["scheme"]:
        return UNCLEAR if address["port"] else MENTION  # "localhost:3000" can be half of a URL; "localhost" is only a word
    whole = bool(address["port"]) or (address["path"] or "/") != "/"
    use = _stored(before, text, whole)
    if use == ENDPOINT and LOCAL_TEST.search(re.split(r"[;}]", before)[-1]):
        return UNCLEAR  # only used when the page itself runs on localhost, as far as the code shows
    return use if whole or use == ENDPOINT else MENTION


def find_local_refs(text: str, file: str) -> list[LocalRef]:
    refs = []
    for m in LOCAL_RE.finditer(text):
        snippet = " ".join(text[max(0, m.start() - SNIPPET_RADIUS):m.end() + SNIPPET_RADIUS].split())
        refs.append(LocalRef(file, m.group(1), snippet, use_of(text, m.start(), m.end())))
    return refs
