"""Журнал требований: что ещё открыто, какая была последняя попытка, чем закрыто."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from uchenik.paths import data_dir

_FILE = "requirement-ledger.json"


def _path():
    return data_dir() / _FILE


def _load() -> dict:
    path = _path()
    if not path.is_file():
        return {"items": []}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"items": []}
    if not isinstance(found, dict) or not isinstance(found.get("items"), list):
        return {"items": []}
    return found


def _save(book: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(book, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _item(book: dict, requirement_id: str) -> dict:
    for item in book["items"]:
        if item["id"] == requirement_id:
            return item
    item = {
        "id": requirement_id,
        "status": "OPEN",
        "reason": "",
        "repeats": 0,
        "evidence": "",
        "doc_hash": "",
        "last_action": "",
        "last_time": "",
    }
    book["items"].append(item)
    return item


def note(requirement_id: str, action: str, reason: str, doc_hash: str) -> dict:
    if not requirement_id.strip() or not action.strip() or not doc_hash.strip():
        raise ValueError("Нужны пункт, действие и отпечаток документов.")
    book = _load()
    item = _item(book, requirement_id.strip())
    if item["status"] in {"SYNTHETIC_PASS", "LIVE_PASS"}:
        raise ValueError("Пункт уже закрыт доказательством. Повторно его не кручу.")
    same = item["reason"] == reason
    repeats = item["repeats"] + 1 if same else 1
    if same and repeats > 2:
        item["status"] = "BLOCKED"
        item["last_action"] = action.strip()[:180]
        item["last_time"] = _now()
        _save(book)
        raise ValueError("Та же причина уже дважды. Дальше по ней не кручусь.")
    item["reason"] = reason[:180]
    item["repeats"] = repeats
    item["doc_hash"] = doc_hash.strip()[:128]
    item["last_action"] = action.strip()[:180]
    item["last_time"] = _now()
    if item["status"] != "BLOCKED":
        item["status"] = "OPEN"
    _save(book)
    return item


def close(requirement_id: str, evidence: str) -> dict:
    if not evidence.strip():
        raise ValueError("Шаг закрывается только с доказательством.")
    book = _load()
    item = _item(book, requirement_id.strip())
    item["evidence"] = evidence.strip()[:300]
    item["status"] = "SYNTHETIC_PASS"
    item["last_action"] = "закрыто"
    item["last_time"] = _now()
    _save(book)
    return item


def resume() -> dict:
    book = _load()
    open_items = [item for item in book["items"] if item["status"] not in {"SYNTHETIC_PASS", "LIVE_PASS"}]
    current = open_items[0] if open_items else None
    return {
        "open": current,
        "done": not open_items and bool(book["items"]),
        "last_action": "" if current is None else current.get("last_action") or "",
        "last_time": "" if current is None else current.get("last_time") or "",
        "count": len(book["items"]),
    }
