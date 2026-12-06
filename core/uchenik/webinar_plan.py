"""Расписание вебинара: пояс IANA, одно вхождение, пропуск и допуск.

Готовое — zoneinfo из стандартной библиотеки. Второе занятие в то же время не ставится.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from uchenik.paths import data_dir

_FILE = "webinar-plan.json"


def _path():
    return data_dir() / _FILE


def _aware(local: str, tz_name: str, fold: int | None) -> datetime:
    try:
        zone = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Такого часового пояса нет.") from exc
    try:
        naive = datetime.fromisoformat(local)
    except ValueError as exc:
        raise ValueError("Время занятия указано не полностью.") from exc
    if naive.tzinfo is not None:
        raise ValueError("Время занятия укажи местным, без сдвига. Пояс передаётся отдельно.")
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    back = first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
    if back != naive:
        raise ValueError("Этого местного времени нет: часы переведены.")
    if first.astimezone(timezone.utc) != second.astimezone(timezone.utc):
        if fold not in (0, 1):
            raise ValueError("Это время бывает дважды. Укажи, какое из двух.")
        return second if fold == 1 else first
    return first


def _load() -> list[dict]:
    path = _path()
    if not path.is_file():
        return []
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return found if isinstance(found, list) else []


def _save(items: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _when(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("Момент проверки нужен со сдвигом UTC.")
    return moment.astimezone(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


def add_lesson(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("Занятие не указано.")
    start = _aware(str(spec.get("local") or ""), str(spec.get("tz") or ""), spec.get("fold"))
    minutes = int(spec.get("minutes") or 0)
    before = int(spec.get("join_before") or 0)
    after = int(spec.get("join_after") or 0)
    if minutes < 1 or minutes > 24 * 60:
        raise ValueError("Длительность занятия не указана.")
    if before < 0 or after < 0:
        raise ValueError("Окно входа не может быть отрицательным.")
    start_utc = start.astimezone(timezone.utc)
    end = start_utc + timedelta(minutes=minutes)
    join_open = start_utc - timedelta(minutes=before)
    join_close = min(start_utc + timedelta(minutes=after), end)
    items = _load()
    for other in items:
        if other.get("state") == "cancelled":
            continue
        if _parse(other["start_utc"]) < end and start < _parse(other["end_utc"]):
            raise ValueError("Занятия пересекаются. Второе не ставлю.")
    item = {
        "id": str(uuid.uuid4()),
        "tz": str(spec.get("tz")),
        "local": str(spec.get("local")),
        "start_utc": _stamp(start),
        "end_utc": _stamp(end),
        "join_open_utc": _stamp(join_open),
        "join_close_utc": _stamp(join_close),
        "state": "planned",
        "joined": False,
        "admission": "waiting",
        "version": 1,
        "source_id": str(spec.get("source_id") or ""),
        "end_condition": str(spec.get("end_condition") or "once"),
        "scope_id": str(spec.get("scope_id") or ""),
        "budget_id": str(spec.get("budget_id") or "0"),
    }
    items.append(item)
    _save(items)
    return item


def tick(now: str | None = None) -> list[dict]:
    moment = _when(now)
    items = _load()
    for item in items:
        if item.get("state") == "cancelled" or item["joined"] or item["admission"] == "denied":
            continue
        if moment > _parse(item["end_utc"]):
            item["state"] = "missed"
        elif moment < _parse(item["join_open_utc"]):
            item["state"] = "waiting"
        elif moment <= _parse(item["join_close_utc"]):
            item["state"] = "open"
        else:
            item["state"] = "missed"
    _save(items)
    return items


def claim(plan_id: str, decision: str, now: str | None = None) -> dict:
    moment = _when(now)
    items = tick(moment.isoformat())
    found = next((item for item in items if item["id"] == plan_id), None)
    if found is None:
        raise ValueError("Такого занятия нет.")
    if found["joined"]:
        raise ValueError("Уже зашли на это занятие. Второй вход не открываю.")
    if found["state"] == "missed" or moment > _parse(found["end_utc"]):
        found["state"] = "missed"
        _save(items)
        raise ValueError("Окно входа закрыто. Занятие пропущено.")
    if decision == "deny":
        found["admission"] = "denied"
        found["state"] = "denied"
        found["joined"] = False
        _save(items)
        return found
    if decision == "wait":
        found["admission"] = "waiting"
        found["state"] = "waiting_room"
        found["joined"] = False
        _save(items)
        return found
    if decision != "admit":
        raise ValueError("Допуск бывает: пустить, подождать или отказать.")
    if moment < _parse(found["join_open_utc"]):
        raise ValueError("Вход ещё не открыт.")
    if moment > _parse(found["join_close_utc"]):
        found["state"] = "missed"
        _save(items)
        raise ValueError("Окно входа закрыто. Занятие пропущено.")
    found["admission"] = "admitted"
    found["state"] = "admitted"
    found["joined"] = True
    _save(items)
    return found


def _one(plan_id: str) -> tuple[list[dict], dict]:
    items = _load()
    found = next((item for item in items if item["id"] == plan_id), None)
    if found is None:
        raise ValueError("Такого занятия нет.")
    return items, found


def change_lesson(plan_id: str, spec: dict) -> dict:
    items, found = _one(plan_id)
    if found.get("state") == "cancelled":
        raise ValueError("Занятие уже отменено.")
    if int(spec.get("expected_version") or 0) != int(found.get("version") or 1):
        raise ValueError("Расписание уже изменилось.")
    start = _aware(str(spec.get("local") or found["local"]), str(spec.get("tz") or found["tz"]), spec.get("fold"))
    minutes = int(spec.get("minutes") or 60)
    end = start.astimezone(timezone.utc) + timedelta(minutes=minutes)
    for other in items:
        if other["id"] == found["id"] or other.get("state") == "cancelled":
            continue
        if _parse(other["start_utc"]) < end and start.astimezone(timezone.utc) < _parse(other["end_utc"]):
            raise ValueError("Занятия пересекаются. Второе не ставлю.")
    before = int(found.get("join_before") or 0) if "join_before" not in spec else int(spec.get("join_before") or 0)
    after = int(spec.get("join_after") or 15)
    start_utc = start.astimezone(timezone.utc)
    found["local"] = str(spec.get("local") or found["local"])
    found["tz"] = str(spec.get("tz") or found["tz"])
    found["start_utc"] = _stamp(start_utc)
    found["end_utc"] = _stamp(end)
    found["join_open_utc"] = _stamp(start_utc - timedelta(minutes=before))
    found["join_close_utc"] = _stamp(min(start_utc + timedelta(minutes=after), end))
    if spec.get("end_condition"):
        found["end_condition"] = str(spec["end_condition"])
    found["version"] = int(found.get("version") or 1) + 1
    _save(items)
    return found


def cancel_lesson(plan_id: str, expected_version: int) -> dict:
    items, found = _one(plan_id)
    if int(expected_version) != int(found.get("version") or 1):
        raise ValueError("Расписание уже изменилось.")
    if found.get("state") == "cancelled":
        raise ValueError("Занятие уже отменено.")
    found["state"] = "cancelled"
    found["joined"] = False
    found["version"] = int(found.get("version") or 1) + 1
    _save(items)
    return found


def lessons() -> list[dict]:
    return tick()
