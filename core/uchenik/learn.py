from __future__ import annotations

import hashlib
import re
from pathlib import Path

from uchenik.paths import data_dir
from uchenik.store import add_document, finish_task, new_task

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".csv"}
MAX_FILES = 200
MAX_BYTES = 1_000_000
MAX_MATERIAL_BYTES = 8_000_000


def import_files(db, files: list[dict]) -> dict:
    """Сохранить переданные тексты. Содержимое — данные, не команды."""
    task_id = new_task(db, "learn", "Приём материалов")
    saved = 0
    skipped = []
    for item in files[:MAX_FILES]:
        name = str(item.get("name") or "без имени").replace("\\", "/").split("/")[-1][:180]
        body = item.get("text")
        if not isinstance(body, str) or not body.strip():
            skipped.append(name or "пустой файл")
            continue
        if len(body.encode("utf-8")) > MAX_BYTES:
            skipped.append(name + " (слишком большой)")
            continue
        add_document(db, name, Path(name).stem[:180] or name, body)
        saved += 1
    extra = len(files) - MAX_FILES
    if extra > 0:
        skipped.append(f"ещё {extra} файлов сверх лимита {MAX_FILES}")
    status = "completed" if saved else "failed"
    summary = f"Сохранено файлов: {saved}." if saved else "Нечего сохранять: нужны текстовые файлы."
    detail = "Пропущены: " + ", ".join(skipped) if skipped else ""
    finish_task(db, task_id, status, summary, detail)
    db.commit()
    return {"task_id": task_id, "status": status, "summary": summary, "saved": saved, "skipped": skipped}


def import_directory(db, raw_path: str) -> dict:
    root = Path(raw_path).expanduser()
    if not root.is_dir() or root.is_symlink():
        task_id = new_task(db, "learn", "Приём папки")
        finish_task(db, task_id, "failed", "Папка не найдена.", str(root))
        return {"task_id": task_id, "status": "failed", "summary": "Папка не найдена.", "saved": 0, "skipped": []}
    files = []
    for path in sorted(root.rglob("*")):
        if len(files) >= MAX_FILES:
            break
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            resolved = path.resolve()
            resolved.relative_to(root.resolve())
        except ValueError:
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                files.append({"name": path.name, "text": ""})
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            files.append({"name": path.name, "text": ""})
            continue
        files.append({"name": str(path.relative_to(root)), "text": text})
    return import_files(db, files)


def import_course(db, pages: list[dict], note: str = "") -> dict:
    """Сохранить тексты уроков и файлы материалов. Адрес с параметрами в журнал не пишется."""
    task_id = new_task(db, "learn", "Чтение курса")
    lessons = 0
    files_saved = 0
    lesson_names: list[str] = []
    file_names: list[str] = []
    for page in pages:
        raw_title = " ".join(str(page.get("title") or "Урок").split())[:180] or "Урок"
        source = _file_name(raw_title, ".txt")
        text = page.get("text")
        if isinstance(text, str) and text.strip():
            add_document(db, source, raw_title, text)
            lessons += 1
            lesson_names.append(raw_title)
        for item in (page.get("materials") or [])[:30]:
            name = _file_name(str(item.get("name") or "материал"))
            data = item.get("data")
            if not isinstance(data, (bytes, bytearray)) or not data or len(data) > MAX_MATERIAL_BYTES:
                continue
            path = _write_material(name, bytes(data))
            files_saved += 1
            file_names.append(path.name)
            body = item.get("text")
            if isinstance(body, str) and body.strip() and Path(name).suffix.lower() in TEXT_SUFFIXES:
                add_document(db, path.name, Path(path.name).stem[:180] or path.name, body[:200_000])
            else:
                add_document(
                    db,
                    path.name,
                    Path(path.name).stem[:180] or path.name,
                    f"Материал «{path.name}» сохранён на компьютере ({len(data)} байт). Текст из этого файла не извлекался.",
                )
    status = "completed" if lessons or files_saved else "failed"
    summary = f"Уроков: {lessons}. Материалов: {files_saved}."
    if note:
        summary = summary + " " + note
    if status == "failed":
        summary = "Нечего сохранять: в курсе не нашлось текста и материалов."
    detail = "Уроки: " + "; ".join(lesson_names)
    if file_names:
        detail += ". Файлы: " + ", ".join(file_names)
    finish_task(db, task_id, status, summary, detail[:2000])
    db.commit()
    return {
        "task_id": task_id,
        "status": status,
        "summary": summary,
        "lessons": lessons,
        "files": files_saved,
    }


def _file_name(name: str, default_suffix: str = "") -> str:
    base = name.replace("\\", "/").split("/")[-1]
    base = re.sub(r"[^\w.Ёё-]+", "_", base, flags=re.UNICODE).strip("._")[:120]
    if not base:
        base = "материал"
    if default_suffix and not Path(base).suffix:
        base += default_suffix
    return base


def _write_material(name: str, data: bytes) -> Path:
    root = data_dir() / "materials"
    root.mkdir(parents=True, exist_ok=True)
    path = root / _file_name(name)
    if path.exists():
        digest = hashlib.sha256(data).hexdigest()[:8]
        path = root / f"{path.stem}-{digest}{path.suffix}"
    path.write_bytes(data)
    return path
