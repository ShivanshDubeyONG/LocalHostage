"""Words that differ in the Windows packages, where there is no pip and no `localhostage` command on the PATH."""
from __future__ import annotations

import os

PACKAGE_ENV = "LOCALHOSTAGE_PACKAGE"  # set by the programs in packaging/windows
PORTABLE, INSTALLED = "1", "app"


def is_packaged() -> bool:
    return os.environ.get(PACKAGE_ENV) in (PORTABLE, INSTALLED)


def save_flow_place() -> str:
    """Where "Save a flow" is found. '' when there is only the command."""
    return {PORTABLE: '"Save a flow", in the folder LocalHostage was extracted to', INSTALLED: '"Save a flow" in the Start menu'}.get(os.environ.get(PACKAGE_ENV, ""), "")


def browser_help() -> str:
    """What to do when the browser does not start."""
    if os.environ.get(PACKAGE_ENV) == INSTALLED:
        return "Install LocalHostage again. Your runs and saved flows stay. Antivirus software can remove files from it."
    if is_packaged():
        return "Extract the ZIP again into a new folder and start LocalHostage from there. Antivirus software can remove files from it."
    return "Run `playwright install chromium` and try again."
