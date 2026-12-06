"""Задачи MCP внутри уже запущенного ядра. Отдельный процесс моста сюда не ходит."""

from __future__ import annotations

import hashlib
import json
import re
import uuid

from uchenik.kb.errors import KbError
from uchenik.store import connect, now

_KEY = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_CONTEXT = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_PATH_KEYS = {"directory", "path", "command", "file", "folder", "cwd", "root"}


def submit_task(arguments: dict) -> dict:
    _reject_paths(arguments)
    intent = " ".join(str(arguments.get("intent") or "").split())
    if not intent:
        raise KbError(400, "VALIDATION_REQUIRED", "Напиши, что сделать.", "Коротко сформулируй задачу.")
    if len(intent) > 2000:
        raise KbError(400, "VALIDATION_REQUIRED", "Задача слишком длинная.", "Сократи формулировку.")
    refs = _refs(arguments.get("source_refs"))
    context_id = _context(arguments.get("context_id"))
    key = _idempotency(arguments.get("idempotency_key"))
    payload = {"intent": intent, "source_refs": refs, "context_id": context_id}
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        if key:
            row = db.execute(
                "SELECT payload_sha, response_json FROM kb_idempotency WHERE operation=? AND key=?",
                ("mcp_submit", key),
            ).fetchone()
            if row:
                if row["payload_sha"] != digest:
                    db.rollback()
                    raise KbError(409, "CONFLICT", "Этот повтор уже относится к другой задаче.", "Начните задачу заново.")
                db.rollback()
                return json.loads(row["response_json"])
        task_id = str(uuid.uuid4())
        stamp = now()
        detail = json.dumps(
            {"context_id": context_id, "source_refs": refs, "result": None},
            ensure_ascii=False,
        )
        summary = "Задача записана. Она ещё не выполнена."
        db.execute(
            "INSERT INTO tasks(id, intent, status, summary, detail, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?)",
            (task_id, intent[:500], "queued", summary, detail, stamp, stamp),
        )
        body = {
            "task_id": task_id,
            "status": "queued",
            "context_id": context_id,
            "summary": summary,
            "done": False,
            "error": None,
            "model_called": False,
        }
        if key:
            db.execute(
                "INSERT INTO kb_idempotency(operation, key, payload_sha, response_json, created_utc) VALUES (?,?,?,?,?)",
                ("mcp_submit", key, digest, json.dumps(body, ensure_ascii=False), stamp),
            )
        db.commit()
        return body
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def task_status(task_id: str) -> dict:
    row = _row(task_id)
    if row is None:
        return {"task_id": task_id, "status": "missing", "error": "NOT_FOUND", "summary": "Такой задачи нет.", "model_called": False}
    return _view(row)


def get_result(task_id: str) -> dict:
    row = _row(task_id)
    if row is None:
        return {"task_id": task_id, "status": "missing", "error": "NOT_FOUND", "summary": "Такой задачи нет.", "result": None, "model_called": False}
    view = _view(row)
    if row["status"] in {"queued", "running", "accepted"}:
        view["error"] = "NOT_READY"
        view["summary"] = "Результата ещё нет."
        view["result"] = None
        return view
    extra = _extra(row["detail"])
    view["result"] = extra.get("result") or row["summary"]
    view["error"] = None
    return view


def cancel_task(task_id: str) -> dict:
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id, intent, status, summary, detail, created_utc, updated_utc FROM tasks WHERE id=?",
            (task_id,),
        ).fetchone()
        if row is None:
            db.rollback()
            return {"task_id": task_id, "status": "missing", "error": "NOT_FOUND", "summary": "Такой задачи нет.", "model_called": False}
        if row["status"] in {"completed", "failed"}:
            db.rollback()
            view = _view(row)
            view["error"] = "ALREADY_FINISHED"
            view["summary"] = "Задача уже закончилась. Отменять нечего."
            return view
        if row["status"] != "cancelled":
            extra = _extra(row["detail"])
            extra["result"] = "Задача отменена."
            db.execute(
                "UPDATE tasks SET status=?, summary=?, detail=?, updated_utc=? WHERE id=?",
                ("cancelled", "Задача отменена.", json.dumps(extra, ensure_ascii=False), now(), task_id),
            )
            db.commit()
            row = db.execute(
                "SELECT id, intent, status, summary, detail, created_utc, updated_utc FROM tasks WHERE id=?",
                (task_id,),
            ).fetchone()
        else:
            db.rollback()
        return _view(row)
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _row(task_id: str):
    db = connect()
    try:
        row = db.execute(
            "SELECT id, intent, status, summary, detail, created_utc, updated_utc FROM tasks WHERE id=?",
            (task_id,),
        ).fetchone()
        return None if row is None else dict(row)
    finally:
        db.close()


def _view(row) -> dict:
    extra = _extra(row["detail"])
    status = row["status"]
    return {
        "task_id": row["id"],
        "status": status,
        "intent": row["intent"],
        "context_id": extra.get("context_id"),
        "summary": row["summary"],
        "done": status in {"completed", "failed", "cancelled"},
        "error": None,
        "model_called": False,
    }


def _extra(detail: str) -> dict:
    if not detail or not str(detail).startswith("{"):
        return {}
    try:
        found = json.loads(detail)
    except json.JSONDecodeError:
        return {}
    return found if isinstance(found, dict) else {}


def _context(value) -> str:
    text = str(value or "").strip()
    if _CONTEXT.fullmatch(text):
        return text
    return "default"


def _idempotency(value) -> str:
    if value is None or value == "":
        return ""
    text = str(value).strip()
    if not _KEY.fullmatch(text):
        raise KbError(400, "VALIDATION_REQUIRED", "Ключ повтора задачи не подходит.", "Оставь поле пустым или передай короткий латинский ключ.")
    return text


def _refs(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise KbError(400, "VALIDATION_REQUIRED", "Ссылки на источники должны быть списком.", "Убери лишнее и повтори.")
    clean = []
    for item in value[:20]:
        text = str(item).strip()
        if _looks_like_path(text):
            raise KbError(400, "FORBIDDEN", "Произвольный путь, папка или команда не принимается: так передать нельзя.", "Папку выбирают в окне Ученика.")
        if text:
            clean.append(text[:200])
    return clean


def _reject_paths(arguments: dict) -> None:
    for key in _PATH_KEYS:
        if key in arguments:
            raise KbError(400, "FORBIDDEN", "Произвольный путь, папка или команда не принимается: так передать нельзя.", "Папку выбирают в окне Ученика.")


def _looks_like_path(text: str) -> bool:
    if not text:
        return False
    if text.startswith(("/", "\\", ".", "~")) or ":\\" in text or text.startswith("\\\\"):
        return True
    return "/" in text or "\\" in text
