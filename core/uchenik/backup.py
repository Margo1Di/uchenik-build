"""Резерв базы занятий и кадров урока. Ключи в копию не входят."""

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
    return {"version": __version__, "backups": names, "note": "Копия хранит занятия и кадры урока. Ключи в неё не входят."}


def _frames_folder(backup_name: str) -> Path | None:
    if not backup_name.startswith("uchenik-") or not backup_name.endswith(".sqlite"):
        return None
    stamp = backup_name[len("uchenik-"):-len(".sqlite")]
    if not stamp or "/" in stamp or stamp.startswith("."):
        return None
    return data_dir() / "backups" / f"uchenik-{stamp}-frames"


def _copy_frames(dest: Path) -> int:
    source = data_dir() / "captures"
    if dest.is_symlink() or not source.is_dir() or source.is_symlink():
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for path in sorted(source.glob("urok-*.png")):
        if not path.is_file() or path.is_symlink():
            continue
        shutil.copy2(path, dest / path.name)
        copied += 1
    return copied


def _restore_frames(backup_name: str) -> int:
    folder = _frames_folder(backup_name)
    if folder is None or not folder.is_dir() or folder.is_symlink():
        return 0
    dest = data_dir() / "captures"
    if dest.is_symlink():
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    restored = 0
    root = folder.resolve()
    for path in sorted(folder.glob("urok-*.png")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            path.resolve().relative_to(root)
        except ValueError:
            continue
        shutil.copy2(path, dest / path.name)
        restored += 1
    return restored


def create_backup() -> dict:
    source = data_dir() / _DB
    if not source.is_file() or source.is_symlink():
        return {"status": "failed", "summary": "Базы ещё нет. Сначала сохраните материалы."}
    folder = data_dir() / "backups"
    if folder.is_symlink():
        return {"status": "failed", "summary": "Папка копий — ссылка, запись остановлена."}
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = folder / f"uchenik-{stamp}.sqlite"
    shutil.copy2(source, target)
    frames = _copy_frames(folder / f"uchenik-{stamp}-frames")
    summary = f"Копия сохранена: {target.name}."
    if frames:
        summary += f" Кадров урока: {frames}."
    return {"status": "completed", "summary": summary, "name": target.name, "frames": frames}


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
    frames = _restore_frames(name)
    summary = f"Занятия восстановлены из {name}."
    if frames:
        summary += f" Кадров урока: {frames}."
    return {"status": "completed", "summary": summary, "frames": frames}
