"""Связь с Мозгом только чтением его схем. Имена инструментов не выдумываются."""

from __future__ import annotations

import json
import os
from pathlib import Path


def read_schemas(folder: Path | None) -> dict:
    if folder is None or not folder.is_dir() or folder.is_symlink():
        return {
            "status": "BLOCKED",
            "tools": [],
            "changed": False,
            "reason": "Схемы Мозга в этой среде не найдены. Ученик работает сам.",
        }
    tools = []
    for path in sorted(folder.glob("*.json")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        name = str(data.get("name") or data.get("title") or "").strip()
        if not name:
            continue
        tools.append({"name": name[:120], "file": path.name})
    if not tools:
        return {
            "status": "BLOCKED",
            "tools": [],
            "changed": False,
            "reason": "В папке Мозга нет схем с именем. Ученик работает сам.",
        }
    return {"status": "SYNTHETIC_PASS", "tools": tools, "changed": False, "reason": ""}


def brain_status() -> dict:
    raw = os.environ.get("UCHENIK_BRAIN_SCHEMAS", "").strip()
    return read_schemas(Path(raw) if raw else None)
