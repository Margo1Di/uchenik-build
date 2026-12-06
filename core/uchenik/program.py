"""Пакет уроков «Учимся вместе»: готовые Markdown и отметки прогресса."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from uchenik.paths import data_dir
from uchenik.store import add_document


def lesson_dir() -> Path | None:
    found = []
    env = os.environ.get("UCHENIK_PROGRAM")
    if env:
        found.append(Path(env))
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        found.append(Path(meipass) / "program")
    here = Path(__file__).resolve()
    found.append(here.parents[2] / "program")
    found.append(Path.cwd() / "program")
    for path in found:
        if path.is_dir() and any(path.glob("*.md")):
            return path
    return None


def _title(text: str, stem: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip() or stem
    return stem


def _progress() -> dict:
    path = data_dir() / "program-progress.json"
    if not path.is_file():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _write_progress(progress: dict) -> None:
    path = data_dir() / "program-progress.json"
    path.write_text(json.dumps(progress, ensure_ascii=False), encoding="utf-8")


def installed() -> list[dict]:
    telegram = False
    try:
        from uchenik.telegram_use import tools_dir

        tools_dir()
        from desktop_setup import standard_desktop_folder

        folder = standard_desktop_folder()
        telegram = bool(folder and Path(folder).is_dir())
    except Exception:
        telegram = False
    rows = [
        ("telegram", "Telegram Desktop", telegram),
        ("code", "VS Code", shutil.which("code") is not None),
        ("claude", "Claude Code", shutil.which("claude") is not None),
    ]
    return [{"id": key, "title": title, "ready": ready} for key, title, ready in rows]


def catalog() -> dict:
    folder = lesson_dir()
    lessons = []
    progress = _progress()
    if folder is not None:
        for path in sorted(folder.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            lessons.append(
                {
                    "id": path.stem,
                    "title": _title(text, path.stem),
                    "body": text,
                    "done": bool(progress.get(path.stem)),
                }
            )
    done = [item["id"] for item in lessons if item["done"]]
    return {"lessons": lessons, "done": done, "checks": installed()}


def mark_done(lesson_id: str) -> dict:
    folder = lesson_dir()
    if folder is None or not (folder / f"{lesson_id}.md").is_file():
        raise ValueError("Такого урока нет.")
    progress = _progress()
    progress[lesson_id] = True
    _write_progress(progress)
    return catalog()


def finish_webinar(db, text: str) -> dict:
    body = text.strip() or "Кадры вебинара сохранены. Речи спикера в этой записи нет."
    add_document(db, "вебинар", "Конспект вебинара", body[:8000])
    db.commit()
    return {"saved": True, "summary": "Конспект лежит в знаниях."}
