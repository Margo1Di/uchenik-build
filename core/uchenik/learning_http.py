"""Контракт экрана после обучения и прав курса. Экраны рисует другая ветка."""

from __future__ import annotations

import re

from uchenik.coursebook import create_plan, create_source, grant_rights, lesson_coverage
from uchenik.kb.changes import apply_change, dismiss, outcome, prepare_add, prepare_create, rollback_change
from uchenik.kb.errors import KbError, fail_body, ok_body
from uchenik.kb.http import _actor
from uchenik.store import connect

_ID = r"[0-9a-fA-F-]{16,80}"


def try_get(handler, parsed) -> bool:
    path = parsed.path
    found = re.fullmatch(rf"/v1/lessons/({_ID}|[^/]{{1,200}})/coverage", path)
    if path != "/v1/learning/outcome" and path != "/v1/courses" and not found:
        return False
    db = connect()
    try:
        if path == "/v1/learning/outcome":
            data = outcome(db)
            summary = "Есть, чему научились." if data["studied"] else "Изученного пока нет."
            handler._send(200, ok_body(summary, data))
        elif path == "/v1/courses":
            rows = db.execute("SELECT id, origin, title, state, version FROM learning_sources ORDER BY created_utc").fetchall()
            handler._send(200, ok_body("Школы.", {"courses": [dict(row) for row in rows]}))
        else:
            data = lesson_coverage(db, found.group(1))
            handler._send(200, ok_body(data.get("title") or "Урок", data, entity_id=data.get("id")))
    except KbError as exc:
        handler._send(exc.status, fail_body(exc))
    finally:
        db.close()
    return True


def try_post(handler, parsed, payload: dict) -> bool:
    path = parsed.path
    action = None
    found_apply = re.fullmatch(rf"/v1/changes/({_ID})/apply", path)
    found_rollback = re.fullmatch(rf"/v1/change-executions/({_ID})/rollback", path)
    if path == "/v1/learning/dismiss":
        action = "dismiss"
    elif path == "/v1/learning/add":
        action = "add"
    elif path == "/v1/learning/create":
        action = "create"
    elif path == "/v1/rights":
        action = "rights"
    elif path == "/v1/sources":
        action = "source"
    elif path == "/v1/learning-plans":
        action = "plan"
    elif found_apply:
        action = "apply"
    elif found_rollback:
        action = "rollback"
    else:
        return False
    db = connect()
    try:
        actor = _actor(handler)
        key = handler.headers.get("Idempotency-Key") or ""
        if action == "dismiss":
            body = dismiss(db, payload, key, actor)
        elif action == "add":
            body = prepare_add(db, payload, key, actor)
        elif action == "create":
            body = prepare_create(db, payload, key, actor)
        elif action == "rights":
            body = grant_rights(db, payload, key, actor)
        elif action == "source":
            body = create_source(db, payload, key, actor)
        elif action == "plan":
            body = create_plan(db, payload, key, actor)
        elif action == "apply":
            body = apply_change(db, found_apply.group(1), payload, key, actor)
        else:
            body = rollback_change(db, found_rollback.group(1), payload, key, actor)
        handler._send(200, body)
    except KbError as exc:
        handler._send(exc.status, fail_body(exc))
    except Exception:
        handler._send(500, fail_body(KbError(500, "CONFLICT", "Не получилось выполнить действие.", "Повторите.")))
    finally:
        db.close()
    return True
