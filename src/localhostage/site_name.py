"""What a deployed project is called in lists, worked out from its address alone: 'My shop' for my-shop-a1b2.onrender.com."""
from __future__ import annotations

import re

# Hosts that give every project its own name under theirs. Anywhere else the domain is the name.
PLATFORMS = ("onrender.com", "vercel.app", "netlify.app", "pages.dev", "fly.dev", "herokuapp.com", "web.app",
             "firebaseapp.com", "up.railway.app", "streamlit.app", "surge.sh", "azurewebsites.net")
# Render and Heroku put this behind a name that is taken: four characters with a digit among them, or twelve hex digits
ADDED = re.compile(r"-(?:(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{4}|(?=[a-f]*\d)[0-9a-f]{12})$")
NO_SITE = "No live address"


def project_name(site: str) -> str:
    """The same name for a page heading, or '' when all there is to go by is an address on this machine or an IP."""
    name = site_name(site)
    return "" if name == NO_SITE or re.fullmatch(r"(localhost|[\d.]+|\[[0-9a-f:]+\])(:\d+)?", name) else name


def site_name(site: str) -> str:
    """The name of the project at a host. A frontend and its API that differ only in what the platform added share it."""
    site = site.lower()
    for platform in PLATFORMS:
        if site.endswith(f".{platform}"):
            label = site.removesuffix(f".{platform}").split(".")[-1]
            words = re.sub(r"[-_]+", " ", ADDED.sub("", label)).strip() or label
            return words[:1].upper() + words[1:]
    return site.removeprefix("www.") or NO_SITE
