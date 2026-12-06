"""The core on its own, with Windows: the user's sign-in starts core/start-core.vbs (HKCU Run, no admin rights), so
Echo listens and the browser and phone work without the app. The app, opened later, finds it running and uses it
(and leaves it running when it closes)."""
from __future__ import annotations

import winreg
from pathlib import Path

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Echo core"
SCRIPT = Path(__file__).resolve().parents[1] / "start-core.vbs"


def command() -> str:
    return f'wscript.exe "{SCRIPT}"'


def enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return winreg.QueryValueEx(k, NAME)[0] == command()
    except OSError:
        return False


def set_enabled(on: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
