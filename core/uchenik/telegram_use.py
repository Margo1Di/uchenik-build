"""Клей к готовому входу Штирлица. Логика входа и чтения живёт в vendor/shtirlits."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path


def tools_dir() -> Path:
    root = Path(__file__).resolve().parents[2] / "vendor" / "shtirlits"
    name = "macos" if sys.platform == "darwin" else "windows"
    folder = root / name / "tools"
    if not folder.is_dir():
        raise ValueError("Файлы входа Штирлица не лежат в поставке.")
    path = str(folder)
    if path not in sys.path:
        sys.path.insert(0, path)
    return folder


def found_folder():
    tools_dir()
    from analytics import Invalid
    from desktop_login import selected_folder
    from desktop_setup import standard_desktop_folder

    try:
        return selected_folder(standard_desktop_folder())
    except Invalid as exc:
        raise ValueError(str(exc)) from None


def desktop_ready() -> bool:
    try:
        tools_dir()
        from personal import vault_path

        path = vault_path()
    except Exception:
        return False
    return path.is_file() and not path.is_symlink()


def connect_from_form(*, passcode: str = "", password: str = "") -> dict:
    tools_dir()
    from analytics import Invalid
    from desktop_login import login_desktop
    from desktop_setup import standard_desktop_folder

    folder = standard_desktop_folder()

    class Dialogs:
        def desktop_setup(self):
            return {"folder": folder, "passcode": passcode or None, "password": password or None}

        def confirm_reconnect(self, name):
            return False

        def desktop_account(self, count):
            return None

    try:
        return asyncio.run(login_desktop(Dialogs()))
    except Invalid as exc:
        raise ValueError(str(exc)) from None
