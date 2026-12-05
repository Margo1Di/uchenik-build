"""Резерв базы занятий. Ключи в копию не входят."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from uchenik import __version__
from uchenik.paths import data_dir

_DB = "uchenik.sqlite"


def list_backups() -> dict:
    folder = data_dir() / "backups"
    names = sorted(path.name for path in folder.glob("uchenik-*.sqlite")) if folder.is_dir() else []
    return {"version": __version__, "backups": names, "note": "Копия хранит занятия. Ключи в неё не входят."}


def create_backup() -> dict:
    source = data_dir() / _DB
    if not source.is_file() or source.is_symlink():
        return {"status": "failed", "summary": "Базы ещё нет. Сначала сохраните материалы."}
    folder = data_dir() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = folder / f"uchenik-{stamp}.sqlite"
    shutil.copy2(source, target)
    return {"status": "completed", "summary": f"Копия сохранена: {target.name}.", "name": target.name}


def restore_backup(name: str) -> dict:
    folder = (data_dir() / "backups").resolve()
    target = (folder / name).resolve()
    try:
        target.relative_to(folder)
    except ValueError:
        return {"status": "failed", "summary": "Такой копии нет."}
    if target.name != name or not target.is_file() or target.is_symlink() or not name.startswith("uchenik-") or not name.endswith(".sqlite"):
        return {"status": "failed", "summary": "Такой копии нет."}
    current = data_dir() / _DB
    if current.is_symlink():
        return {"status": "failed", "summary": "База — ссылка, восстановление остановлено."}
    shutil.copy2(target, current)
    return {"status": "completed", "summary": f"Занятия восстановлены из {name}."}
