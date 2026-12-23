"""Words that differ in the Windows package, where there is no pip and no `localhostage` command on the PATH."""
from __future__ import annotations

import os

PACKAGE_ENV = "LOCALHOSTAGE_PACKAGE"  # set by LocalHostage.exe, see packaging/windows


def is_packaged() -> bool:
    return os.environ.get(PACKAGE_ENV) == "1"


def browser_help() -> str:
    """What to do when the browser does not start."""
    if is_packaged():
        return "Extract the ZIP again into a new folder and start LocalHostage from there. Antivirus software can remove files from it."
    return "Run `playwright install chromium` and try again."
