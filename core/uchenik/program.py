"""Каталог агентов: встроенные карточки и папка своих."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

from uchenik.paths import data_dir
from uchenik.store import add_document

_SLUG = re.compile(r"[^0-9A-Za-zа-яА-ЯёЁ_-]+")


def lesson_dir() -> Path | None:
    found = []
    env = os.environ.get("UCHENIK_PROGRAM")
    if env:
        found.append(Path(env))
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", ""))
        found.append(root / "program")
        found.append(root / "uchenik" / "cards")
    else:
        here = Path(__file__).resolve()
        found.append(here.parents[2] / "program")
        found.append(here.parent / "cards")
    found.append(Path.cwd() / "program")
    for path in found:
        try:
            if path.is_dir() and any(path.glob("*.md")):
                return path
        except OSError:
            continue
    return None


def user_dir() -> Path:
    path = data_dir() / "agents"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _split(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    meta: dict = {}
    key = ""
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        if line.startswith("- "):
            if key:
                meta.setdefault(key, [])
                if isinstance(meta[key], list):
                    meta[key].append(line[2:].strip())
            continue
        if ":" in line and not line.startswith(" "):
            name, value = line.split(":", 1)
            key = name.strip()
            value = value.strip()
            meta[key] = value if value else []
    body = text[end + 4 :].lstrip("\n")
    return meta, body


def _heading(body: str) -> tuple[str, str]:
    """Имя урока — первый заголовок. Из текста карточки он убирается, чтобы не повторяться."""
    lines = body.splitlines()
    if len(lines) >= 3 and lines[0].strip() == "<!--" and lines[1].startswith("# ") and lines[2].strip() == "-->":
        title = lines[1][2:].strip()
        rest = lines[3:]
    elif lines and lines[0].startswith("# "):
        title = lines[0][2:].strip()
        rest = lines[1:]
    else:
        return "", body.strip()
    if rest and not rest[0].strip():
        rest = rest[1:]
    return title, "\n".join(rest).strip()


def _title(meta: dict, body: str, stem: str) -> str:
    heading, _rest = _heading(body)
    if heading:
        return heading
    name = meta.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return stem


def _body(body: str) -> str:
    _title, rest = _heading(body)
    return rest


def _sign_ready(signs) -> bool:
    if not isinstance(signs, list):
        return False
    for item in signs:
        text = str(item).strip()
        if text.startswith("which:"):
            if shutil.which(text.split(":", 1)[1].strip()):
                return True
            continue
        raw = text.replace("%APPDATA%", os.environ.get("APPDATA", ""))
        raw = raw.replace("%LOCALAPPDATA%", os.environ.get("LOCALAPPDATA", ""))
        raw = raw.replace("%USERPROFILE%", str(Path.home()))
        raw = os.path.expandvars(raw)
        if raw.startswith("~"):
            raw = str(Path.home()) + raw[1:]
        path = Path(raw)
        if any(ch in path.name for ch in "*?"):
            parent = path.parent
            if parent.is_dir() and any(parent.glob(path.name)):
                return True
            continue
        if path.exists():
            return True
    return False


def _ready(meta: dict) -> bool:
    if sys.platform == "win32":
        signs = meta.get("win")
    elif sys.platform == "darwin":
        signs = meta.get("mac")
    else:
        signs = meta.get("linux") or meta.get("win")
    return _sign_ready(signs)


def _read_card(path: Path, *, own: bool) -> dict:
    text = path.read_text(encoding="utf-8")
    meta, body = _split(text)
    title = _title(meta, body, path.stem)
    ready = _ready(meta)
    return {
        "id": path.stem,
        "title": title,
        "body": _body(body),
        "ready": ready,
        "mode": "использовать" if ready else "поставить",
        "own": own,
        "done": bool(_progress().get(path.stem)),
    }


def _cards() -> list[dict]:
    found = []
    folder = lesson_dir()
    if folder is not None:
        for path in sorted(folder.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                found.append(_read_card(path, own=False))
    own = user_dir()
    for path in sorted(own.glob("*.md")):
        if path.is_file() and not path.is_symlink():
            found.append(_read_card(path, own=True))
    return found


def catalog() -> dict:
    lessons = _cards()
    return {
        "lessons": lessons,
        "done": [item["id"] for item in lessons if item["done"]],
        "checks": [{"id": item["id"], "title": item["title"], "ready": item["ready"]} for item in lessons],
    }


def mark_done(lesson_id: str) -> dict:
    if not any(item["id"] == lesson_id for item in _cards()):
        raise ValueError("Такого урока нет.")
    progress = _progress()
    progress[lesson_id] = True
    _write_progress(progress)
    return catalog()


def remove_card(lesson_id: str) -> dict:
    path = user_dir() / f"{lesson_id}.md"
    if not path.is_file() or path.is_symlink():
        raise ValueError("Этот урок из поставки. Его не удаляю.")
    path.unlink()
    return catalog()


def _instruction(folder: Path) -> str:
    for name in ("AGENTS.md", "CLAUDE.md", "README.md", "readme.md"):
        path = folder / name
        if path.is_file() and not path.is_symlink():
            return path.read_text(encoding="utf-8", errors="replace")[:8000]
    return ""


def _slug(name: str) -> str:
    cleaned = _SLUG.sub("-", name).strip("-")[:40]
    return cleaned or "agent"


def add_from_folder(folder: str) -> dict:
    path = Path(folder)
    if not path.is_dir() or path.is_symlink():
        raise ValueError("Папка не найдена.")
    text = _instruction(path)
    if not text.strip():
        raise ValueError("В папке нет инструкции. Нужен AGENTS.md, CLAUDE.md или README.")
    body = _body(text)
    try:
        from uchenik.settings import load_public, read_key

        key = read_key()
        public = load_public()
        base = str(public.get("base_url") or "").strip()
        model = str(public.get("model") or "").strip()
        if key and base and model:
            from uchenik.dialogue import openai_complete

            made = openai_complete(
                base,
                key,
                model,
                [{"role": "user", "content": "Сделай короткий урок для новичка по этой инструкции. Первой строкой не пиши заголовок.\n\n" + text[:4000]}],
            ).strip()
            if made:
                body = _body(made)
    except Exception:
        body = _body(text)
    stem = "my-" + _slug(path.name)
    card = "---\nname: " + path.name.replace("\n", " ")[:80] + "\n---\n\n" + body + "\n"
    target = user_dir() / f"{stem}.md"
    if target.exists():
        raise ValueError("Такой агент уже в списке.")
    target.write_text(card, encoding="utf-8")
    return catalog()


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


def _summarize(transcript: str) -> str:
    if not transcript.strip():
        return ""
    try:
        from uchenik.mind import complete_user

        return complete_user(
            "По расшифровке вебинара напиши три коротких блока: Конспект, Шаги, Домашка.\n\n" + transcript[:6000]
        ).strip()
    except Exception:
        return ""


def finish_webinar(db, text: str) -> dict:
    from uchenik.loopback import marks, stop_listen

    heard = stop_listen()
    frames = sorted(p.name for p in (data_dir() / "captures").glob("urok-*.png")) if (data_dir() / "captures").is_dir() else []
    parts = []
    note = text.strip()
    if note:
        parts.append(note)
    summary = _summarize(heard)
    if summary:
        parts.append(summary)
    parts.append("Расшифровка:\n" + (heard or "Речи в этой записи нет."))
    if marks():
        lines = [f"- {item['label']}: {item['text']}" if item.get("text") else f"- {item['label']}" for item in marks()]
        parts.append("Моменты:\n" + "\n".join(lines))
    from uchenik.kb.screen import read_lesson

    lesson = read_lesson(heard or note, [{"id": name, "readable": False} for name in frames])
    if lesson["steps"]:
        parts.append("Шаги из речи:\n" + "\n".join(f"- {step}" for step in lesson["steps"]))
    if lesson["visual_only"]:
        parts.append("Только на экране, в шаги не беру:\n" + "\n".join(f"- {item}" for item in lesson["visual_only"]))
    if lesson["unreadable"]:
        parts.append("Кадр не разобран:\n" + "\n".join(f"- {item}" for item in lesson["unreadable"]))
    if lesson["gaps"]:
        parts.append("Пропуски:\n" + "\n".join(f"- {item}" for item in lesson["gaps"]))
    body = "\n\n".join(parts)[:20000]
    add_document(db, "вебинар", "Конспект вебинара", body)
    db.commit()
    return {"saved": True, "summary": "Конспект лежит в знаниях.", "heard": bool(heard), "frames": len(frames)}
