"""Чтение учебных каналов по правилам Штирлица, без его файлов и без чужих ключей.

Только явно выбранный канал, только если это broadcast и ID совпал.
Личные чаты, группы и боты пропускаются. Отправки нет.
Свой api_id и api_hash человек вводит в окне. Живой вход здесь не выполняется.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from uchenik.paths import data_dir


def _secret_path() -> Path:
    return data_dir() / "telegram.api"


def _write_private(path: Path, payload: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def public_status() -> dict:
    path = _secret_path()
    ready = path.is_file() and not path.is_symlink() and path.stat().st_size > 0
    return {
        "api_set": ready,
        "read_only": True,
        "live": False,
        "note": "Ученик ничего не отправляет в Telegram. Личные чаты и группы не читаются. Живой вход начнётся, когда вы введёте свои данные с my.telegram.org в этом окне.",
    }


def save_api(api_id: str, api_hash: str) -> dict:
    ident = str(api_id or "").strip()
    digest = str(api_hash or "").strip()
    if not ident.isdigit() or not 4 <= len(ident) <= 12:
        raise ValueError("Номер приложения должен состоять из цифр.")
    if not digest.isalnum() or not 16 <= len(digest) <= 64:
        raise ValueError("Ключ приложения введите целиком, без пробелов.")
    _write_private(_secret_path(), json.dumps({"api_id": ident, "api_hash": digest}).encode("utf-8"))
    return public_status()


def clear_api() -> dict:
    path = _secret_path()
    if path.exists() and not path.is_symlink():
        path.unlink()
    return public_status()


def is_chosen_broadcast(entity, expected_id: str) -> bool:
    return bool(getattr(entity, "broadcast", False)) and str(getattr(entity, "id", "")) == str(expected_id)


def texts_from_messages(channel_id: str, messages: list) -> dict:
    """Только непустой текст. Медиа без текста не выдаются за содержание."""
    posts = []
    skipped = 0
    seen = set()
    for message in messages:
        if not is_chosen_broadcast(getattr(message, "chat", None) or getattr(message, "peer", message), channel_id) and getattr(message, "chat", None) is not None:
            skipped += 1
            continue
        body = str(getattr(message, "message", None) or getattr(message, "text", None) or "").strip()
        if not body:
            skipped += 1
            continue
        message_id = getattr(message, "id", None)
        if type(message_id) is not int:
            skipped += 1
            continue
        key = (str(channel_id), message_id)
        if key in seen:
            continue
        seen.add(key)
        posts.append({"channel_id": str(channel_id), "message_id": message_id, "text": body})
    return {"posts": posts, "skipped": skipped, "read_only": True}


def channels_from_folder(peers: list, entities: dict) -> dict:
    """Каналы из явно перечисленных элементов. Группы и люди пропускаются."""
    kept = []
    skipped = 0
    for peer in peers:
        kind = getattr(peer, "kind", "")
        ident = str(getattr(peer, "id", ""))
        if kind != "channel":
            skipped += 1
            continue
        entity = entities.get(ident)
        if entity is None or not is_chosen_broadcast(entity, ident):
            skipped += 1
            continue
        kept.append({"id": ident, "title": str(getattr(entity, "title", "") or "Канал")[:160]})
    return {"channels": kept, "skipped": skipped, "read_only": True}
