"""What check_installer.py needs to see and close real windows: the Win32 calls, and nothing about LocalHostage's pages."""
from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Callable

user32 = ctypes.WinDLL("user32")
Each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WM_CLOSE, WM_KEYDOWN, WM_KEYUP, BM_CLICK, SW_MINIMIZE = 0x10, 0x100, 0x101, 0xF5, 6


def programs(folder: Path | str) -> dict[int, str]:
    """Every program that runs from this folder or names it on its command line, by process id."""
    query = "Get-CimInstance Win32_Process | Where-Object { $_.Name -ne 'powershell.exe' } | ForEach-Object { \"$($_.ProcessId)|$($_.Name)|$($_.ExecutablePath)|$($_.CommandLine)\" }"
    lines = subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True, errors="replace").stdout.splitlines()
    rows = [line.split("|", 2) for line in lines if line.count("|") >= 3]
    return {int(pid): name.lower() for pid, name, rest in rows if str(folder).lower() in rest.lower()}


def wait(until: Callable[[], object], seconds: float = 30) -> object:
    end = time.monotonic() + seconds
    while not (found := until()) and time.monotonic() < end:
        time.sleep(0.2)
    return found


def text(window: int) -> str:
    buffer = ctypes.create_unicode_buffer(2000)
    user32.GetWindowTextW(window, buffer, 2000)
    return buffer.value


def kind(window: int) -> str:
    buffer = ctypes.create_unicode_buffer(200)
    user32.GetClassNameW(window, buffer, 200)
    return buffer.value


def children(window: int, untitled: bool = False) -> dict[int, str]:
    """The visible texts and buttons in a window."""
    found: dict[int, str] = {}

    def add(child: int, _: int) -> bool:
        if user32.IsWindowVisible(child) and (text(child) or untitled):
            found[child] = text(child)
        return True

    user32.EnumChildWindows(window, Each(add), 0)
    return found


def window_of(pid: int, title: str = "") -> int:
    """The visible top window of a process, or 0."""
    found: list[int] = []

    def add(window: int, _: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(window) and text(window) and title in text(window):
            found.append(window)
        return True

    user32.EnumWindows(Each(add), 0)
    return found[0] if found else 0


def titled(words: str) -> str:
    """The title of the first visible window, of any program, that starts with these words."""
    found: list[str] = []

    def add(window: int, _: int) -> bool:
        if user32.IsWindowVisible(window) and text(window).startswith(words):
            found.append(text(window))
        return True

    user32.EnumWindows(Each(add), 0)
    return found[0] if found else ""


def close(window: int) -> None:
    user32.PostMessageW(window, WM_CLOSE, 0, 0)


def press(button: int) -> None:
    user32.PostMessageW(button, BM_CLICK, 0, 0)


def press_enter(window: int) -> None:
    """Give the Enter key to the web page in a window, whether or not the window is in front."""
    page = [child for child in children(window, True) if kind(child) == "Chrome_WidgetWin_1"][0]
    for message in (WM_KEYDOWN, WM_KEYUP):
        user32.PostMessageW(page, message, 0x0D, 0x1C0001 | (0xC0000000 if message == WM_KEYUP else 0))


def minimize(window: int) -> None:
    user32.ShowWindow(window, SW_MINIMIZE)


def is_sharp(window: int) -> bool:
    """Whether the window draws at the scale of its screen itself. If not, Windows stretches it and the text is blurry."""
    user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
    return user32.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(user32.GetWindowDpiAwarenessContext(window))) == 2


def is_in_front(window: int) -> bool:
    return user32.GetForegroundWindow() == window and not user32.IsIconic(window)
