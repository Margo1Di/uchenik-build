from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("UCHENIK_HOME")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / "Uchenik"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "Uchenik"
    else:
        path = Path.home() / ".local" / "share" / "uchenik"
    path.mkdir(parents=True, exist_ok=True)
    return path


def ui_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")) / "ui"
    return Path(__file__).resolve().parents[2] / "ui"
