"""Чтение учебных каналов по правилам Штирлица, без его файлов и без чужих ключей.

Только явно выбранный канал, только если это broadcast и ID совпал.
Личные чаты и боты не читаются. Учебная группа — только после отдельного разрешения.
Отправки нет. Живой вход здесь не запускается.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone

from uchenik.paths import data_dir
from uchenik.secret_file import delete_secret, is_private, read_secret, secret_path, write_secret
from uchenik.store import add_document, finish_task, new_task
from uchenik.telegram_borrow import BORROW
from uchenik.telegram_state import fresh, load, update

_HASH = re.compile(r"^[a-fA-F0-9]{32}$")
_APP_ID = re.compile(r"^[0-9]{1,10}$")
_EPOCH = "1970-01-01T00:00:00+00:00"


class FloodWait(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__("flood")
        self.seconds = max(0, int(seconds))


def _api_path():
    return secret_path("telegram.api")


def _api_ready() -> bool:
    found = _load_api()
    return bool(found and found.get("api_id") and found.get("api_hash"))


def _load_api() -> dict | None:
    raw = read_secret("telegram.api")
    if not raw:
        return None
    try:
        found = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    return found


def _drop_stray() -> None:
    """Старый файл из каталога данных, если сессия уже лежит в LOCALAPPDATA."""
    stray = data_dir() / "telegram.api"
    current = _api_path()
    try:
        same = stray.resolve() == current.resolve()
    except OSError:
        same = False
    if same:
        return
    if stray.is_symlink():
        raise ValueError("Старый файл Telegram — ссылка. Он не прочитан и не удалён.")
    if stray.exists():
        stray.unlink()


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Нужно время с часовым поясом.")
    return value.astimezone(timezone.utc).replace(microsecond=0)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Дата записана неверно.") from None
    return _utc(found)


def _now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc).replace(microsecond=0)
    return _utc(now)


def _digest(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def public_status() -> dict:
    state = load()
    source = state["source"]
    plan = source.get("plan")
    view = None
    if isinstance(plan, dict):
        view = {
            "version": plan.get("version") or 0,
            "mode": plan.get("mode"),
            "start_utc": plan.get("start_utc"),
            "end_utc": plan.get("end_utc"),
            "sources": [
                {"id": item.get("id"), "title": item.get("title"), "kind": item.get("kind")}
                for item in plan.get("sources") or []
            ],
            "folders": [
                {"id": item.get("id"), "title": item.get("title"), "channel_ids": list(item.get("channel_ids") or [])}
                for item in plan.get("folders") or []
            ],
            "pending": list(source.get("pending_sources") or []),
        }
    return {
        "api_set": _api_ready(),
        "api_private": is_private(_api_path()) if _api_path().is_file() else False,
        "read_only": True,
        "live": False,
        "live_claim": BORROW["live"],
        "consent": bool(source.get("consent")),
        "revoked": bool(source.get("revoked")),
        "auth_required": bool(source.get("auth_required")),
        "rights": dict(source.get("rights") or {}),
        "plan": view,
        "gaps": list(source.get("gaps") or []),
        "flood_wait": _flood_active(_now(None)),
        "note": _note(source),
        "shtirlits_modified": False,
    }


def _note(source: dict) -> str:
    parts = [
        "Ученик ничего не отправляет в учебные каналы.",
        "Личные переписки и боты не читаются.",
        "Живой вход не запущен: отдельная проверка ещё не пройдена.",
    ]
    if source.get("revoked"):
        parts.append("Доступ к учебным каналам отозван.")
    elif not source.get("consent"):
        parts.append("Нужно ваше согласие на отдельный вход.")
    elif not _api_ready():
        parts.append("Данные приложения ещё не сохранены.")
    else:
        parts.append("Данные приложения лежат в защищённом хранилище этой учётной записи.")
    if source.get("auth_required"):
        parts.append("Вход нужно повторить.")
    if source.get("gaps"):
        parts.append("Есть пропуски. Удалённое и недоступное не восстанавливается.")
    return " ".join(parts)


def save_api(api_id: str, api_hash: str, *, consent: bool = False) -> dict:
    if not consent:
        raise ValueError("Нужно ваше согласие на отдельный вход. Чужие ключи Ученик не принимает.")
    ident = str(api_id or "").strip()
    digest = str(api_hash or "").strip()
    if not _APP_ID.fullmatch(ident) or not 0 < int(ident) < 2**31:
        raise ValueError("Номер приложения должен быть числом с официальной страницы.")
    if not _HASH.fullmatch(digest):
        raise ValueError("Ключ приложения — 32 знака с официальной страницы, без пробелов.")
    _drop_stray()
    write_secret("telegram.api", json.dumps({"api_id": ident, "api_hash": digest}).encode("utf-8"))
    update(_mark_consented)
    return public_status()


def _mark_consented(data: dict) -> None:
    data["source"]["consent"] = True
    data["source"]["revoked"] = False
    data["source"]["auth_required"] = False


def clear_api() -> dict:
    """Отозвать данные приложения. Уже сохранённые тексты остаются, если их разрешили хранить."""
    delete_secret("telegram.api")
    _drop_stray()

    def mutate(data: dict) -> None:
        data["source"]["consent"] = False
        data["source"]["revoked"] = True
        data["source"]["auth_required"] = False
        data["source"]["session_until"] = None
        data["source"]["flood_until"] = None
        data["source"]["rights"] = fresh()["source"]["rights"]
        data["source"]["plan"] = None
        data["source"]["cursors"] = {}
        data["source"]["pending_sources"] = []

    update(mutate)
    return public_status()


def revoke_source() -> dict:
    return clear_api()


def model_may_quote(source: str) -> bool:
    """Согласие читать канал не разрешает отдавать его текст модели."""
    text = str(source or "")
    if not (text.startswith("telegram:канал:") or text.startswith("telegram:группа:")):
        return True
    state = load()["source"]
    if state.get("revoked"):
        return False
    rights = state.get("rights") or {}
    return bool(rights.get("read") and rights.get("infer") and rights.get("external_model"))


def is_chosen_broadcast(entity, expected_id: str) -> bool:
    return bool(getattr(entity, "broadcast", False)) and str(getattr(entity, "id", "")) == str(expected_id)


def texts_from_messages(channel_id: str, messages: list) -> dict:
    """Только непустой текст выбранного канала. Медиа без текста не выдаются за содержание."""
    posts = []
    skipped = 0
    seen = set()
    for message in messages:
        chat = getattr(message, "chat", None)
        if chat is not None and not is_chosen_broadcast(chat, channel_id):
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


def _peer_key(peer: dict) -> tuple[str, str]:
    kind = str(peer.get("kind") or "")
    ident = str(peer.get("id") or "")
    if kind not in {"channel", "chat", "user", "bot"} or not ident.isdigit() or int(ident) <= 0:
        raise ValueError("Неизвестный элемент. Нужен устойчивый номер, название не заменяет его.")
    return kind, ident


def snapshot_folder(folder: dict) -> dict:
    """Снимок одной папки. Автоматические правила не раскрываются списком всех чатов."""
    if not isinstance(folder, dict):
        raise ValueError("Папка не указана.")
    folder_id = folder.get("id")
    if type(folder_id) is not int or folder_id <= 0:
        raise ValueError("Выберите конкретную папку.")
    if folder.get("automatic"):
        raise ValueError("У папки автоматические правила. Выберите папку, куда каналы добавлены вручную. Личные диалоги не просматриваются.")
    title = str(folder.get("title") or "Папка").strip()[:160] or "Папка"
    excluded = set()
    for peer in folder.get("exclude") or []:
        excluded.add(_peer_key(peer))
    channels = []
    skipped = 0
    seen = set()
    for peer in list(folder.get("include") or []) + list(folder.get("pinned") or []):
        if not isinstance(peer, dict):
            skipped += 1
            continue
        key = _peer_key(peer)
        if key in excluded or key in seen:
            continue
        seen.add(key)
        kind, ident = key
        if kind != "channel" or not peer.get("broadcast"):
            skipped += 1
            continue
        channels.append({"id": ident, "title": str(peer.get("title") or "Канал")[:160], "kind": "broadcast"})
    channels.sort(key=lambda item: item["id"])
    body = {"folder_id": folder_id, "channels": channels}
    return {
        "id": folder_id,
        "title": title,
        "channels": channels,
        "channel_ids": [item["id"] for item in channels],
        "skipped": skipped,
        "snapshot_sha256": _digest(body),
    }


def _qualify_group(group: dict) -> dict:
    if not isinstance(group, dict):
        raise ValueError("Группа не указана.")
    kind = str(group.get("kind") or "chat")
    if kind in {"user", "bot"} or group.get("broadcast"):
        raise ValueError("Личные чаты и боты не читаются.")
    if not group.get("qualified") or not group.get("participants_ok") or not group.get("content_ok"):
        raise ValueError("Учебную группу нужно отметить отдельно: разрешение участников и право на материал. Иначе она не читается.")
    key_kind, ident = _peer_key({"kind": "chat", "id": group.get("id")})
    if key_kind != "chat":
        raise ValueError("Личные чаты и боты не читаются.")
    return {"id": ident, "title": str(group.get("title") or "Учебная группа")[:160], "kind": "group"}


def _rights(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Нужно отдельно разрешить чтение.")
    if raw.get("send"):
        raise ValueError("Ученик не отправляет сообщения в каналы и группы.")
    rights = {
        "metadata": True,
        "read": bool(raw.get("read")),
        "retain": bool(raw.get("retain")),
        "infer": bool(raw.get("infer")),
        "external_model": bool(raw.get("external_model")),
        "send": False,
    }
    if rights["external_model"] and not rights["infer"]:
        raise ValueError("Передачу модели нужно разрешить отдельно от чтения, вместе с разбором материала.")
    if not rights["read"]:
        raise ValueError("Сначала разрешите чтение выбранных источников. Доступ к аккаунту сам по себе этого не даёт.")
    return rights


def set_plan(spec: dict, *, now: datetime | None = None) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("План чтения не указан.")
    if not spec.get("consent_read"):
        raise ValueError("Нужно согласие читать именно эти источники.")
    state = load()["source"]
    if not state.get("consent") or not _api_ready():
        raise ValueError("Сначала сохраните свои данные приложения и согласие на отдельный вход.")
    current = 0
    if isinstance(state.get("plan"), dict):
        current = int(state["plan"].get("version") or 0)
    expected = spec.get("expected_version")
    if expected is not None and int(expected) != current:
        raise ValueError("Список источников уже изменился. Откройте его ещё раз, ничего не прочитано.")
    mode = spec.get("mode")
    if mode not in {"once", "regular"}:
        raise ValueError("Выберите разовое чтение или только новые сообщения.")
    rights = _rights(spec.get("rights") or {})
    moment = _now(now)
    start = _parse_time(spec.get("start_utc")) or datetime.fromisoformat(_EPOCH)
    end = _parse_time(spec.get("end_utc"))
    if end is not None and end > moment:
        raise ValueError("Будущий период нельзя выгрузить.")
    if end is not None and start >= end:
        raise ValueError("Начало периода должно быть раньше конца.")
    sources = []
    seen: set[tuple[str, str]] = set()
    for peer in spec.get("peers") or []:
        if not isinstance(peer, dict):
            raise ValueError("Источник указан не полностью.")
        kind = str(peer.get("kind") or "")
        if kind in {"user", "bot"}:
            raise ValueError("Личные чаты и боты не читаются.")
        if kind != "channel" or not peer.get("broadcast"):
            raise ValueError("Отдельно можно выбрать только канал. Группа подключается своим разрешением.")
        _, ident = _peer_key({"kind": "channel", "id": peer.get("id")})
        key = ("broadcast", ident)
        if key in seen:
            continue
        seen.add(key)
        sources.append({"id": ident, "title": str(peer.get("title") or "Канал")[:160], "kind": "broadcast"})
    folders = []
    for folder in spec.get("folders") or []:
        snap = snapshot_folder(folder)
        for channel in snap["channels"]:
            key = ("broadcast", channel["id"])
            if key in seen:
                previous = next(item for item in sources if item["id"] == channel["id"] and item["kind"] == "broadcast")
                if previous["title"] != channel["title"]:
                    raise ValueError("Данные одного канала в папках расходятся. Обновите выбор.")
                continue
            seen.add(key)
            sources.append(channel)
        folders.append(
            {
                "id": snap["id"],
                "title": snap["title"],
                "channel_ids": snap["channel_ids"],
                "snapshot_sha256": snap["snapshot_sha256"],
            }
        )
    for group in spec.get("qualified_groups") or []:
        ready = _qualify_group(group)
        key = ("group", ready["id"])
        if key in seen:
            continue
        seen.add(key)
        sources.append(ready)
    if not sources:
        raise ValueError("Выберите хотя бы один учебный канал или разрешённую группу. Все подписки сами не включаются.")

    def mutate(data: dict) -> None:
        data["source"]["rights"] = rights
        data["source"]["pending_sources"] = []
        data["source"]["plan"] = {
            "version": current + 1,
            "mode": mode,
            "start_utc": start.isoformat(),
            "end_utc": None if end is None else end.isoformat(),
            "sources": sources,
            "folders": folders,
            "saved_utc": moment.isoformat(),
        }

    update(mutate)
    return public_status()


def rescan_folder(folder: dict) -> dict:
    """Новые каналы в папке не добавляются молча."""
    snap = snapshot_folder(folder)
    plan = load()["source"].get("plan")
    if not isinstance(plan, dict):
        raise ValueError("Сначала сохраните выбор папки.")
    stored = next((item for item in plan.get("folders") or [] if item.get("id") == snap["id"]), None)
    if stored is None:
        raise ValueError("Эта папка не была выбрана. История не читалась.")
    old = set(stored.get("channel_ids") or [])
    new = set(snap["channel_ids"])
    extra = sorted(new - old)
    missing = sorted(old - new)

    def mutate(data: dict) -> None:
        data["source"]["pending_sources"] = extra
        if missing:
            data["source"]["gaps"].append(
                {
                    "folder_id": snap["id"],
                    "missing": missing,
                    "note": "Этих каналов больше нет в папке. Ученик не ищет их в других местах.",
                }
            )
            data["source"]["gaps"] = data["source"]["gaps"][-20:]

    update(mutate)
    return {"added": [], "pending": extra, "missing": missing, "unchanged": sorted(old & new), "read_only": True}


def note_session(until: datetime) -> None:
    """Отметка входа от будущего живого адаптера. Сама по себе сеть не открывается."""
    stamp = _utc(until).isoformat()

    def mutate(data: dict) -> None:
        data["source"]["session_until"] = stamp
        data["source"]["auth_required"] = False

    update(mutate)


def note_flood(seconds: int, now: datetime | None = None) -> None:
    moment = _now(now)
    until = (moment.timestamp() + max(0, int(seconds)))

    def mutate(data: dict) -> None:
        data["source"]["flood_until"] = datetime.fromtimestamp(until, timezone.utc).replace(microsecond=0).isoformat()

    update(mutate)


def _flood_active(now: datetime) -> bool:
    raw = load()["source"].get("flood_until")
    found = _parse_time(raw) if raw else None
    return bool(found and found > now)


def _session_blocked(now: datetime) -> bool:
    source = load()["source"]
    if source.get("auth_required") or source.get("revoked") or not source.get("consent"):
        return True
    until = _parse_time(source.get("session_until")) if source.get("session_until") else None
    if until is not None and until <= now:
        return True
    return False


def _mark_auth_required() -> None:
    def mutate(data: dict) -> None:
        data["source"]["auth_required"] = True

    update(mutate)


def mark_deleted(source_id: str, message_id: int) -> dict:
    key = f"{source_id}:{int(message_id)}"

    def mutate(data: dict) -> None:
        deleted = list(data["source"].get("deleted") or [])
        if key not in deleted:
            deleted.append(key)
        data["source"]["deleted"] = deleted[-500:]
        data["source"]["gaps"].append(
            {"source_id": str(source_id), "message_id": int(message_id), "note": "Сообщение удалено. Восстанавливать его Ученик не будет."}
        )
        data["source"]["gaps"] = data["source"]["gaps"][-20:]

    update(mutate)
    task_note = "Сообщение удалено в Telegram. Восстанавливать его Ученик не будет."
    return {"deleted": True, "restored": False, "note": task_note}


def _record_gap(source_id: str, start: int, end: int) -> None:
    if end < start:
        return

    def mutate(data: dict) -> None:
        data["source"]["gaps"].append(
            {
                "source_id": str(source_id),
                "from_id": start,
                "to_id": end,
                "note": "Этих сообщений нет в полученном ряду. Ученик их не восстанавливает.",
            }
        )
        data["source"]["gaps"] = data["source"]["gaps"][-20:]

    update(mutate)


def ingest_messages(db, messages: list, *, now: datetime | None = None) -> dict:
    """Принять уже полученные сообщения. Сеть не открывает и модель не вызывает."""
    moment = _now(now)
    source = load()["source"]
    if not source.get("rights", {}).get("read") or source["rights"].get("send"):
        return {"saved": 0, "skipped": len(messages), "reason": "forbidden", "model_called": False, "read_only": True}
    if _flood_active(moment) or _session_blocked(moment):
        if _session_blocked(moment):
            _mark_auth_required()
        reason = "flood_wait" if _flood_active(moment) else "authorization_required"
        return {"saved": 0, "skipped": len(messages), "reason": reason, "model_called": False, "read_only": True}
    plan = source.get("plan")
    if not isinstance(plan, dict):
        return {"saved": 0, "skipped": len(messages), "reason": "no_plan", "model_called": False, "read_only": True}
    catalog = list(plan.get("sources") or [])
    deleted = set(source.get("deleted") or [])
    grouped: dict[str, list[dict]] = {}
    skipped = 0
    for message in messages:
        if not isinstance(message, dict):
            skipped += 1
            continue
        peer = message.get("peer") if isinstance(message.get("peer"), dict) else {}
        ident = str(peer.get("id") or message.get("source_id") or "")
        matches = [item for item in catalog if item.get("id") == ident]
        if peer.get("broadcast") is True:
            matches = [item for item in matches if item.get("kind") == "broadcast"]
        elif peer.get("broadcast") is False:
            matches = [item for item in matches if item.get("kind") == "group"]
        if len(matches) != 1:
            skipped += 1
            continue
        chosen = matches[0]
        message_id = message.get("message_id")
        if type(message_id) is not int:
            skipped += 1
            continue
        if f"{ident}:{message_id}" in deleted:
            skipped += 1
            continue
        body = str(message.get("text") or "").strip()
        if not body:
            skipped += 1
            continue
        grouped.setdefault(f"{chosen['kind']}:{ident}", []).append(
            {
                "message_id": message_id,
                "text": body,
                "title": chosen["title"],
                "kind": chosen["kind"],
                "source_id": ident,
            }
        )
    saved = 0
    edited = 0
    retain = bool(source["rights"].get("retain"))
    task_id = new_task(db, "telegram", "Учебный материал из Telegram")
    for cursor_key, rows in grouped.items():
        rows.sort(key=lambda item: item["message_id"])
        ident = rows[0]["source_id"]
        cursor = int((source.get("cursors") or {}).get(cursor_key, {}).get("last_message_id") or 0)
        ids = [row["message_id"] for row in rows]
        if plan.get("mode") == "regular" and cursor and ids and ids[0] > cursor + 1:
            _record_gap(ident, cursor + 1, ids[0] - 1)
        previous = cursor
        for message_id in ids:
            if previous and message_id > previous + 1:
                _record_gap(ident, previous + 1, message_id - 1)
            previous = message_id
        seen = dict(load()["source"].get("seen") or {})
        highest = cursor
        for row in rows:
            if plan.get("mode") == "regular" and row["message_id"] <= cursor:
                skipped += 1
                continue
            prefix = "канал" if row["kind"] == "broadcast" else "группа"
            key = f"{prefix}:{ident}:{row['message_id']}"
            digest = hashlib.sha256(row["text"].encode("utf-8")).hexdigest()
            prior = seen.get(key)
            if prior == digest:
                skipped += 1
                highest = max(highest, row["message_id"])
                continue
            source_name = f"telegram:{prefix}:{ident}:{row['message_id']}"
            if prior:
                source_name += ":правка"
                edited += 1
            if retain:
                add_document(db, source_name, row["title"], row["text"])
                saved += 1
            else:
                skipped += 1
            seen[key] = digest
            highest = max(highest, row["message_id"])

        def mutate(data: dict, cursor_key=cursor_key, highest=highest, seen=seen) -> None:
            data["source"]["seen"] = seen
            data["source"]["cursors"][cursor_key] = {"last_message_id": highest, "updated_utc": moment.isoformat()}

        update(mutate)
        source = load()["source"]
    if saved:
        summary = f"Сохранено учебных сообщений: {saved}."
        status = "completed"
    elif not retain:
        summary = "Чтение разрешено, хранение — нет. Тексты не записаны."
        status = "completed"
    else:
        summary = "Новых учебных сообщений нет."
        status = "completed"
    detail = "Это учебный материал, не разбор чужих каналов. Модель сама не вызывалась."
    if edited:
        detail += f" Правок: {edited}."
    finish_task(db, task_id, status, summary, detail)
    db.commit()
    return {
        "task_id": task_id,
        "saved": saved,
        "edited": edited,
        "skipped": skipped,
        "reason": "stored" if retain else "not_retained",
        "model_called": False,
        "read_only": True,
        "status": status,
        "summary": summary,
    }


def collect_allowed(client, *, now: datetime | None = None, max_posts: int = 200, budget_seconds: int = 30) -> dict:
    """Только чтение уже разрешённого плана. Клиент передаёт вызывающий. Сеть сами не открываем."""
    import time

    moment = _now(now)
    state = load()["source"]
    plan = state.get("plan")
    coverage = []
    if not isinstance(plan, dict):
        return {"posts": [], "coverage": coverage, "read_only": True, "complete": False, "reason": "no_plan"}
    rights = state.get("rights") or {}
    if not rights.get("read") or rights.get("send"):
        return {"posts": [], "coverage": coverage, "read_only": True, "complete": False, "reason": "forbidden", "stopped": True}
    if _flood_active(moment):
        return {"posts": [], "coverage": coverage, "read_only": True, "complete": False, "reason": "flood_wait", "stopped": True}
    if _session_blocked(moment):
        _mark_auth_required()
        return {"posts": [], "coverage": coverage, "read_only": True, "complete": False, "reason": "authorization_required", "stopped": True}
    if type(max_posts) is not int or not 1 <= max_posts <= 20000:
        raise ValueError("Лимит сообщений от 1 до 20000.")
    if not 1 <= budget_seconds <= 3600:
        raise ValueError("Некорректный предел времени чтения.")
    deadline = time.monotonic() + budget_seconds
    posts = []
    seen = set()
    stopped = False
    end = _parse_time(plan.get("end_utc")) or moment
    start = _parse_time(plan.get("start_utc")) or datetime.fromisoformat(_EPOCH)
    for source in plan.get("sources") or []:
        row = {"source_id": source["id"], "kind": source["kind"], "status": "unavailable", "reason": "not_attempted", "ignored_without_text": 0}
        coverage.append(row)
        if stopped or time.monotonic() >= deadline:
            row["reason"] = "budget_or_previous_stop"
            continue
        try:
            if not client.is_user_authorized():
                row["reason"] = "authorization_required"
                _mark_auth_required()
                stopped = True
                continue
            entity = client.get_entity(source["id"])
            if str(getattr(entity, "id", "")) != str(source["id"]):
                row["reason"] = "id_mismatch"
                continue
            broadcast = bool(getattr(entity, "broadcast", False))
            if source["kind"] == "broadcast" and not broadcast:
                row["reason"] = "not_confirmed_broadcast_channel"
                continue
            if source["kind"] == "group" and broadcast:
                row["reason"] = "not_the_qualified_group"
                continue
            row.update(status="partial", reason="reading")
            cursor_key = f"{source['kind']}:{source['id']}"
            cursor = int((load()["source"].get("cursors") or {}).get(cursor_key, {}).get("last_message_id") or 0)
            iterator = iter(client.iter_messages(entity, offset_date=end))
            exhausted = False
            while True:
                if time.monotonic() >= deadline:
                    row["reason"] = "time_budget"
                    stopped = True
                    break
                try:
                    message = next(iterator)
                except StopIteration:
                    exhausted = True
                    break
                created = getattr(message, "date", None)
                if created is None or getattr(created, "tzinfo", None) is None:
                    row["reason"] = "bad_date"
                    stopped = True
                    break
                created = created.astimezone(timezone.utc)
                if created < start:
                    exhausted = True
                    break
                if created >= end:
                    continue
                message_id = getattr(message, "id", None)
                if type(message_id) is not int:
                    row["ignored_without_text"] += 1
                    continue
                if plan.get("mode") == "regular" and message_id <= cursor:
                    exhausted = True
                    break
                body = str(getattr(message, "message", None) or getattr(message, "text", None) or "").strip()
                if not body:
                    row["ignored_without_text"] += 1
                    continue
                key = (str(source["id"]), message_id)
                if key in seen:
                    continue
                if len(posts) >= max_posts:
                    row["reason"] = "post_limit"
                    stopped = True
                    break
                seen.add(key)
                posts.append(
                    {
                        "peer": {"id": source["id"], "kind": "channel" if source["kind"] == "broadcast" else "chat", "broadcast": broadcast},
                        "source_id": source["id"],
                        "message_id": message_id,
                        "text": body,
                        "published_at": created.isoformat(),
                    }
                )
            if exhausted and row["reason"] == "reading":
                row.update(status="complete", reason="history_boundary_reached")
        except FloodWait as exc:
            note_flood(exc.seconds, moment)
            row["reason"] = "FloodWait"
            row["status"] = "partial"
            stopped = True
        except (TimeoutError, ConnectionError, OSError):
            row["reason"] = "connection"
            stopped = True
        except Exception as exc:
            row["reason"] = type(exc).__name__
            if "FloodWait" in type(exc).__name__:
                seconds = int(getattr(exc, "seconds", 0) or 0)
                if seconds:
                    note_flood(seconds, moment)
                stopped = True
    return {
        "posts": posts,
        "coverage": coverage,
        "read_only": True,
        "stopped": stopped,
        "complete": bool(coverage) and all(row["status"] == "complete" for row in coverage) and not stopped,
        "live": False,
    }


def pull(db, client, *, now: datetime | None = None) -> dict:
    collected = collect_allowed(client, now=now)
    if collected.get("reason") in {"forbidden", "flood_wait", "authorization_required", "no_plan"}:
        task_id = new_task(db, "telegram", "Чтение учебных каналов")
        summary = {
            "forbidden": "Чтение не разрешено.",
            "flood_wait": "Telegram просит подождать. Ученик не обходит эту паузу.",
            "authorization_required": "Вход нужно повторить. Чтение остановлено.",
            "no_plan": "Сначала выберите учебный канал.",
        }[collected["reason"]]
        finish_task(db, task_id, "failed", summary, "Живой вход не подменяется.")
        db.commit()
        collected.update(task_id=task_id, summary=summary, saved=0, model_called=False)
        return collected
    stored = ingest_messages(db, collected.get("posts") or [], now=now)
    stored["coverage"] = collected.get("coverage")
    stored["complete"] = collected.get("complete")
    stored["live"] = False
    return stored


def study_from_phrase(db, phrase: str, *, now: datetime | None = None, origin: str = "окно") -> dict | None:
    low = " ".join((phrase or "").lower().split())
    if "изучи канал" in low:
        return _queue_study(db, "once", origin, "Изучить канал с начала")
    if ("изучи новые" in low) or ("новые материалы" in low and "папк" in low):
        return _queue_study(db, "regular", origin, "Изучить новые материалы папки")
    if "груп" in low and "учебн" in low and any(word in low for word in ("нов", "покаж", "изуч")):
        return _queue_group(db, origin)
    return None


def _stored_titles(db, prefix: str) -> list[str]:
    rows = db.execute(
        "SELECT title, source FROM documents WHERE source LIKE ? ORDER BY id DESC LIMIT 8",
        (prefix + "%",),
    ).fetchall()
    return [f"{row['title']} ({row['source']})" for row in rows]


def _queue_study(db, mode: str, origin: str, title: str) -> dict:
    plan = load()["source"].get("plan")
    sources = []
    if isinstance(plan, dict):
        sources = [item for item in plan.get("sources") or [] if item.get("kind") == "broadcast"]
    task_id = new_task(db, "telegram", title)
    if not sources:
        summary = "Сначала выберите учебный канал в окне. Все подписки сами не включаются."
        finish_task(db, task_id, "failed", summary, f"Откуда: {origin}. Живое чтение не запускалось.")
        db.commit()
        return {"task_id": task_id, "status": "failed", "summary": summary, "model_called": False}
    if plan.get("mode") != mode:
        summary = "Команда не совпала с сохранённым режимом. Измените его в окне. Ничего не прочитано."
        finish_task(db, task_id, "failed", summary, f"Откуда: {origin}.")
        db.commit()
        return {"task_id": task_id, "status": "failed", "summary": summary, "model_called": False}
    titles = _stored_titles(db, "telegram:канал:")
    detail = "Живое чтение не запускалось. Уже сохранённое: " + ("; ".join(titles) if titles else "пока пусто")
    summary = "Команда принята и ждёт разрешённого входа. Сеть не открывалась."
    finish_task(db, task_id, "queued", summary, detail[:2000])
    db.commit()
    return {"task_id": task_id, "status": "queued", "summary": summary, "model_called": False, "known": titles}


def _queue_group(db, origin: str) -> dict:
    plan = load()["source"].get("plan")
    groups = []
    if isinstance(plan, dict):
        groups = [item for item in plan.get("sources") or [] if item.get("kind") == "group"]
    task_id = new_task(db, "telegram", "Что нового в учебной группе")
    if not groups:
        summary = "Учебная группа не выбрана. Личные чаты для этого не подходят."
        finish_task(db, task_id, "failed", summary, f"Откуда: {origin}.")
        db.commit()
        return {"task_id": task_id, "status": "failed", "summary": summary, "model_called": False}
    titles = _stored_titles(db, "telegram:группа:")
    detail = "Живое чтение не запускалось. Уже сохранённое: " + ("; ".join(titles) if titles else "пока пусто")
    summary = "Запрос по учебной группе принят. Сеть не открывалась."
    finish_task(db, task_id, "queued", summary, detail[:2000])
    db.commit()
    return {"task_id": task_id, "status": "queued", "summary": summary, "model_called": False, "known": titles}
