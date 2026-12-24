"""Words that differ in the Windows packages, where there is no pip and no `localhostage` command on the PATH."""
from __future__ import annotations

import os

from markupsafe import Markup

PACKAGE_ENV = "LOCALHOSTAGE_PACKAGE"  # set by the programs in packaging/windows
PORTABLE, INSTALLED, IN_WINDOW = "1", "app", "window"  # in_window: the installed app shows the dashboard itself
SAVE_FLOW_LINK = "/save-a-flow"  # not a page: the window opens the tool when this is clicked (MainWindow.cs)


def is_packaged() -> bool:
    return os.environ.get(PACKAGE_ENV) in (PORTABLE, INSTALLED, IN_WINDOW)


def save_flow_place() -> str:
    """Where "Save a flow" is found. '' when there is only the command."""
    places = {
        PORTABLE: '"Save a flow", in the folder LocalHostage was extracted to',
        INSTALLED: '"Save a flow" in the LocalHostage window',
        IN_WINDOW: Markup('<a href="{}">Save a flow</a>').format(SAVE_FLOW_LINK),
    }
    return places.get(os.environ.get(PACKAGE_ENV, ""), "")


def save_flow_link() -> str:
    """What to click for it. '' outside of the window, where nothing would answer."""
    return SAVE_FLOW_LINK if os.environ.get(PACKAGE_ENV) == IN_WINDOW else ""


def browser_help() -> str:
    """What to do when the browser does not start."""
    if os.environ.get(PACKAGE_ENV) in (INSTALLED, IN_WINDOW):
        return "Install LocalHostage again. Your runs and saved flows stay. Antivirus software can remove files from it."
    if is_packaged():
        return "Extract the ZIP again into a new folder and start LocalHostage from there. Antivirus software can remove files from it."
    return "Run `playwright install chromium` and try again."
