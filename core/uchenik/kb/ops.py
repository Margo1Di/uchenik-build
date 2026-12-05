from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from uchenik.kb.errors import KbError
from uchenik.store import now

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

KIND_LABEL = {
    "concept": "понятие",
    "principle": "принцип",
    "method": "метод",
    "procedure": "процедура",
    "limitation": "ограничение",
    "criterion": "критерий",
    "error": "ошибка",
    "example": "пример",
    "observation": "наблюдение",
    "note": "заметка",
    "condition": "уточнение",
    "unfinished": "мысль",
}

STATUS_LABEL = {
    "theory": "Изучено",
    "practice_ready": "Изучено · готовится к практике",
    "in_progress": "Осваивается",
    "partial": "Частично освоено",
    "verified": "Освоено",
    "not_confirmed": "Не подтверждено",
    "blocked": "Нужен инструмент · изученное сохранено",
}

PROPOSAL_LABEL = {
    "draft": "Черновик",
    "pending": "На рассмотрении",
    "deferred": "Отложено",
    "rejected": "Отклонено",
    "approved": "Одобрено, не применено",
    "revoked": "Одобрение отозвано",
    "applied": "Применено",
}

SIGNIFICANCE_LABEL = {
    "educational": "для учёбы",
    "personal": "ваша пометка",
    "practical": "для дела",
    "prospective": "пока без применения",
    "cross": "связано с другим",
    "critical": "важно не перепутать",
}


def canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(payload: dict) -> str:
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def require_key(key: str) -> str:
    found = (key or "").strip()
    if not _UUID.match(found):
        raise KbError(400, "VALIDATION_REQUIRED", "Нужен ключ повтора запроса.", "Повторите действие из окна.")
    return found


def only(payload: dict, allowed: set[str]) -> None:
    extra = sorted(set(payload) - allowed)
    if extra:
        raise KbError(400, "VALIDATION_REQUIRED", "В запросе есть лишнее поле.", "Уберите лишнее и повторите.")


def need_version(actual: int, expected) -> None:
    if not isinstance(expected, int) or isinstance(expected, bool) or expected < 1:
        raise KbError(400, "VALIDATION_REQUIRED", "Нужна версия записи.", "Откройте запись заново.")
    if actual != expected:
        raise KbError(409, "CONFLICT", "Запись уже изменилась. Откройте её заново.", "Обновите страницу.")


def later(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()


def expired(stamp: str) -> bool:
    return stamp < now()


def add_task(db, intent: str, summary: str, status: str, detail: str = "") -> str:
    task_id = str(uuid.uuid4())
    stamp = now()
    db.execute(
        "INSERT INTO tasks(id, intent, status, summary, detail, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?)",
        (task_id, intent, status, summary, detail[:2000], stamp, stamp),
    )
    return task_id


def touch_task(db, task_id: str, status: str, summary: str, detail: str = "") -> None:
    db.execute(
        "UPDATE tasks SET status=?, summary=?, detail=?, updated_utc=? WHERE id=?",
        (status, summary, detail[:2000], now(), task_id),
    )


def mutate(db, operation: str, key: str, payload: dict, work):
    """Один ключ повтора — один результат. Другое тело с тем же ключом отклоняется."""
    require_key(key)
    payload_sha = digest(payload)
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            "SELECT payload_sha, response_json FROM kb_idempotency WHERE operation=? AND key=?",
            (operation, key),
        ).fetchone()
        if row:
            if row["payload_sha"] != payload_sha:
                db.rollback()
                raise KbError(409, "CONFLICT", "Этот повтор уже относится к другому запросу.", "Начните действие заново.")
            db.rollback()
            return json.loads(row["response_json"])
        body = work()
        db.execute(
            "INSERT INTO kb_idempotency(operation, key, payload_sha, response_json, created_utc) VALUES (?,?,?,?,?)",
            (operation, key, payload_sha, json.dumps(body, ensure_ascii=False), now()),
        )
        db.commit()
        return body
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise


def human_only(actor: str) -> None:
    if actor != "human":
        raise KbError(403, "FORBIDDEN", "Это решение может принять только человек в окне Ученика.", "Откройте окно Ученика.")
