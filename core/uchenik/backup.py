"""Резерв базы занятий и проверка номера версии. Ключи в копию не входят."""

from __future__ import annotations

import http.client
import json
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


def version_from_tag(tag: str) -> str:
    prefix = "uchenik-v"
    if not tag.startswith(prefix):
        return ""
    return tag[len(prefix):].split("-", 1)[0]


def check_update() -> dict:
    """Смотрит опубликованные выпуски. Черновики и закрытый репозиторий отсюда не видны."""
    current = __version__
    try:
        connection = http.client.HTTPSConnection("api.github.com", timeout=8)
        connection.request(
            "GET",
            "/repos/Margo1Di/uchenik-build/releases?per_page=5",
            headers={"User-Agent": "uchenik", "Accept": "application/vnd.github+json"},
        )
        response = connection.getresponse()
        raw = response.read()
    except OSError:
        return {"status": "failed", "summary": "Не удалось проверить обновление.", "current": current}
    if response.status != 200:
        return {"status": "failed", "summary": "Список выпусков сейчас недоступен.", "current": current}
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {"status": "failed", "summary": "Ответ об обновлении не разобран.", "current": current}
    versions = []
    if isinstance(found, list):
        for item in found:
            if not isinstance(item, dict) or item.get("draft"):
                continue
            version = version_from_tag(str(item.get("tag_name") or ""))
            if version:
                versions.append(version)
    if not versions:
        return {"status": "completed", "summary": f"Сейчас {current}. Опубликованной более новой версии не видно.", "current": current}
    newest = versions[0]
    if newest == current:
        summary = f"У вас уже {current}."
    else:
        summary = f"Сейчас {current}. В открытом списке есть {newest}. Новую версию ставит человек установщиком."
    return {"status": "completed", "summary": summary, "current": current, "seen": newest}
