"""Резерв через SQLite online backup. Живой файл не копируется поверх себя.

Секреты и папка runtime в резерв не входят. Восстановление открывает
отдельный экземпляр и не заменяет текущую базу.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from uchenik import __version__
from uchenik.lifecycle import append_event, instance_id
from uchenik.migrate import current_version
from uchenik.paths import data_dir
from uchenik.store import connect

_DB = "uchenik.sqlite"


def list_backups() -> dict:
    folder = data_dir() / "backups"
    names = sorted(path.name for path in folder.glob("uchenik-*.sqlite")) if folder.is_dir() else []
    return {
        "version": __version__,
        "backups": names,
        "note": "Копия хранит занятия и кадры урока. Ключи в неё не входят. Восстановление открывается отдельно.",
    }


def _stamp_from(name: str) -> str:
    if not name.startswith("uchenik-") or not name.endswith(".sqlite"):
        return ""
    stamp = name[len("uchenik-"):-len(".sqlite")]
    if not stamp or stamp.startswith(".") or "/" in stamp or "\\" in stamp:
        return ""
    return stamp


def _frames_folder(backup_name: str) -> Path | None:
    stamp = _stamp_from(backup_name)
    if not stamp:
        return None
    return data_dir() / "backups" / f"uchenik-{stamp}-frames"


def _manifest_path(backup_name: str) -> Path | None:
    stamp = _stamp_from(backup_name)
    if not stamp:
        return None
    return data_dir() / "backups" / f"uchenik-{stamp}.manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _online_backup(source: Path, target: Path) -> None:
    if target.exists():
        target.unlink()
    src = sqlite3.connect(source, timeout=5)
    dst = sqlite3.connect(target, timeout=5)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _integrity(path: Path) -> str:
    db = sqlite3.connect(path, timeout=5)
    try:
        row = db.execute("PRAGMA integrity_check").fetchone()
    finally:
        db.close()
    return str(row[0] if row else "")


def _copy_frames(dest: Path) -> list[dict]:
    source = data_dir() / "captures"
    files: list[dict] = []
    if dest.is_symlink() or not source.is_dir() or source.is_symlink():
        return files
    dest.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.glob("urok-*.png")):
        if not path.is_file() or path.is_symlink():
            continue
        shutil.copy2(path, dest / path.name)
        saved = dest / path.name
        files.append({"name": f"frames/{path.name}", "sha256": _sha256(saved), "bytes": saved.stat().st_size})
    return files


def create_backup() -> dict:
    source = data_dir() / _DB
    if not source.is_file() or source.is_symlink():
        return {"status": "failed", "summary": "Базы ещё нет. Сначала сохрани материалы."}
    folder = data_dir() / "backups"
    if folder.is_symlink():
        return {"status": "failed", "summary": "Папка копий — ссылка, запись остановлена."}
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = f"uchenik-{stamp}.sqlite"
    target = folder / name
    try:
        _online_backup(source, target)
    except sqlite3.Error:
        if target.exists() and not target.is_symlink():
            target.unlink()
        return {"status": "failed", "summary": "Не удалось снять согласованную копию базы."}
    check = _integrity(target)
    if check != "ok":
        target.unlink()
        return {"status": "failed", "summary": "Копия базы не прошла проверку целостности."}
    frames = _copy_frames(folder / f"uchenik-{stamp}-frames")
    db = connect()
    try:
        schema = current_version(db)
    finally:
        db.close()
    files = [{"name": name, "sha256": _sha256(target), "bytes": target.stat().st_size}, *frames]
    manifest = {
        "schema_version": 1,
        "db_schema": schema,
        "app_version": __version__,
        "created_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "instance_id": instance_id(),
        "files": files,
        "integrity": "ok",
        "secrets_included": False,
    }
    manifest_path = folder / f"uchenik-{stamp}.manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    db = connect()
    try:
        append_event(db, "backup", "backup.created", {"name": name, "integrity": "ok"})
    finally:
        db.close()
    summary = f"Копия сохранена: {name}. Целостность проверена. Ключи в неё не входят."
    if frames:
        summary += f" Кадров урока: {len(frames)}."
    return {"status": "completed", "summary": summary, "name": name, "frames": len(frames), "integrity": "ok"}


def _load_manifest(name: str) -> tuple[dict | None, str]:
    path = _manifest_path(name)
    folder = (data_dir() / "backups").resolve()
    if path is None:
        return None, "Такой копии нет."
    try:
        target = path.resolve()
        target.relative_to(folder)
    except ValueError:
        return None, "Такой копии нет."
    if not target.is_file() or target.is_symlink():
        return None, "У копии нет манифеста. Восстановление остановлено."
    try:
        found = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "Манифест копии не читается."
    if not isinstance(found, dict) or found.get("secrets_included") is not False:
        return None, "Манифест копии не подходит."
    return found, ""


def _check_files(name: str, manifest: dict) -> str:
    folder = data_dir() / "backups"
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        return "Манифест копии пустой."
    for item in files:
        if not isinstance(item, dict):
            return "Манифест копии повреждён."
        rel = str(item.get("name") or "")
        digest = str(item.get("sha256") or "")
        if rel.startswith("frames/"):
            path = folder / f"uchenik-{_stamp_from(name)}-frames" / rel.split("/", 1)[1]
        elif rel == name:
            path = folder / name
        else:
            return "Манифест ссылается на лишний файл."
        if not path.is_file() or path.is_symlink() or _sha256(path) != digest:
            return "Файл копии не совпал с манифестом."
    return ""


def restore_backup(name: str) -> dict:
    folder = (data_dir() / "backups").resolve()
    target = (folder / name).resolve()
    try:
        target.relative_to(folder)
    except ValueError:
        return {"status": "failed", "summary": "Такой копии нет."}
    if target.name != name or not target.is_file() or target.is_symlink() or not _stamp_from(name):
        return {"status": "failed", "summary": "Такой копии нет."}
    manifest, error = _load_manifest(name)
    if error or manifest is None:
        return {"status": "failed", "summary": error or "Манифест копии не подходит."}
    mismatch = _check_files(name, manifest)
    if mismatch:
        return {"status": "failed", "summary": mismatch}
    if _integrity(target) != "ok":
        return {"status": "failed", "summary": "Копия не прошла проверку целостности. Текущие занятия не тронуты."}
    instance = str(uuid.uuid4())
    home = data_dir() / "instances" / instance
    if home.exists():
        return {"status": "failed", "summary": "Не удалось открыть отдельную копию."}
    home.mkdir(parents=True)
    restored = home / _DB
    try:
        _online_backup(target, restored)
    except sqlite3.Error:
        shutil.rmtree(home, ignore_errors=True)
        return {"status": "failed", "summary": "Отдельную копию открыть не удалось. Текущие занятия не тронуты."}
    if _integrity(restored) != "ok":
        shutil.rmtree(home, ignore_errors=True)
        return {"status": "failed", "summary": "Отдельная копия не прошла проверку целостности."}
    frames_src = _frames_folder(name)
    frame_count = 0
    if frames_src is not None and frames_src.is_dir() and not frames_src.is_symlink():
        frames_dest = home / "captures"
        frames_dest.mkdir()
        root = frames_src.resolve()
        for path in sorted(frames_src.glob("urok-*.png")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                path.resolve().relative_to(root)
            except ValueError:
                continue
            shutil.copy2(path, frames_dest / path.name)
            frame_count += 1
    opened = sqlite3.connect(restored, timeout=5)
    opened.row_factory = sqlite3.Row
    try:
        knowledge = [row["sha256"] for row in opened.execute("SELECT sha256 FROM documents ORDER BY id")]
        tasks = [row["id"] for row in opened.execute("SELECT id FROM tasks ORDER BY created_utc")]
    except sqlite3.Error:
        knowledge, tasks = [], []
    finally:
        opened.close()
    summary = f"Копия {name} открыта отдельно. Текущие занятия не заменены."
    if frame_count:
        summary += f" Кадров урока: {frame_count}."
    return {
        "status": "completed",
        "summary": summary,
        "instance_id": instance,
        "frames": frame_count,
        "integrity": "ok",
        "knowledge_ids": knowledge,
        "task_ids": tasks,
        "live_replaced": False,
    }


def export_instance(dest: Path) -> dict:
    """Архив для другого экземпляра: база, хеш и проверка целостности. Ключей внутри нет."""
    source = data_dir() / _DB
    if not source.is_file() or source.is_symlink():
        return {"status": "failed", "summary": "Базы ещё нет. Сначала сохрани материалы."}
    dest.parent.mkdir(parents=True, exist_ok=True)
    folder = dest.parent / (dest.stem + "-pack")
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    database = folder / _DB
    try:
        _online_backup(source, database)
    except sqlite3.Error:
        shutil.rmtree(folder, ignore_errors=True)
        return {"status": "failed", "summary": "Не удалось снять копию для переноса."}
    if _integrity(database) != "ok":
        shutil.rmtree(folder, ignore_errors=True)
        return {"status": "failed", "summary": "Копия для переноса не прошла проверку целостности."}
    manifest = {
        "schema_version": 1,
        "integrity": "ok",
        "secrets_included": False,
        "sha256": _sha256(database),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if dest.exists():
        dest.unlink()
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(database, _DB)
        archive.write(folder / "manifest.json", "manifest.json")
    shutil.rmtree(folder, ignore_errors=True)
    return {"status": "completed", "summary": "Архив для другого экземпляра готов. Целостность проверена.", "path": str(dest), "integrity": "ok"}


def import_instance(archive: Path, home: Path) -> dict:
    """Проверяет архив и открывает его в другом каталоге. Текущую базу не заменяет."""
    if home.resolve() == data_dir().resolve():
        return {"status": "failed", "summary": "Импорт только в другой экземпляр. Текущие занятия не тронуты."}
    if not archive.is_file() or archive.is_symlink():
        return {"status": "failed", "summary": "Архива нет."}
    scratch = home.parent / (home.name + "-check")
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as packed:
            names = set(packed.namelist())
            if names != {_DB, "manifest.json"}:
                return {"status": "failed", "summary": "В архиве лишние файлы. Импорт остановлен."}
            packed.extractall(scratch)
        manifest = json.loads((scratch / "manifest.json").read_text(encoding="utf-8"))
        database = scratch / _DB
        if manifest.get("secrets_included") is not False or manifest.get("sha256") != _sha256(database):
            return {"status": "failed", "summary": "Архив не совпал с манифестом. Импорт остановлен."}
        if _integrity(database) != "ok":
            return {"status": "failed", "summary": "Архив не прошёл проверку целостности. Импорт остановлен."}
        if home.exists():
            shutil.rmtree(home)
        home.mkdir(parents=True)
        shutil.copy2(database, home / _DB)
    except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError):
        return {"status": "failed", "summary": "Архив не читается. Импорт остановлен."}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return {"status": "completed", "summary": "Данные открыты в другом экземпляре. Текущие занятия не заменены.", "integrity": "ok", "live_replaced": False}
