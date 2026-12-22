"""What the built-in demo apps are called for people. The check each one triggers is in demo.py."""
from __future__ import annotations

# app name -> (title, what the demo shows)
DEMOS = {
    "wrong_host": ("Wrong API host", "The live page calls a different API server."),
    "localhost_baked": ("Localhost left in the build", "The live bundle still contains a localhost URL."),
    "cors_missing": ("Blocked by CORS", "The live API does not allow the page's origin."),
    "http_500": ("API returns 500", "The live API answers with a server error."),
    "undefined_url": ("Undefined in a URL", "The live page requests a URL with 'undefined' in it."),
    "same_answer": ("Same answer every time", "The live app ignores what was typed."),
    "none": ("Two working apps", "Both sides are fine, so nothing is reported."),
}


def demo_title(name: str) -> str:
    return DEMOS[name][0] if name in DEMOS else name
