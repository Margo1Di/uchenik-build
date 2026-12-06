"""Контракт экрана после обучения и прав курса. Экраны рисует другая ветка."""

from __future__ import annotations

import re

from uchenik.brain_link import brain_status
from uchenik.coursebook import create_plan, create_source, grant_rights, lesson_coverage
from uchenik.kb.changes import apply_change, dismiss, outcome, prepare_add, prepare_create, revoke_change, rollback_change
from uchenik.ledger import close, note, resume
from uchenik.webinar_plan import add_lesson, claim, lessons, tick
from uchenik.kb.errors import KbError, fail_body, ok_body
from uchenik.kb.http import _actor
from uchenik.store import connect

_ID = r"[0-9a-fA-F-]{16,80}"


def try_get(handler, parsed) -> bool:
    path = parsed.path
    found = re.fullmatch(rf"/v1/lessons/({_ID}|[^/]{{1,200}})/coverage", path)
    if path not in {"/v1/learning/outcome", "/v1/courses", "/v1/webinar/plan", "/v1/brain", "/v1/ledger"} and not found:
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
        elif path == "/v1/webinar/plan":
            handler._send(200, ok_body("Расписание.", {"lessons": lessons()}))
        elif path == "/v1/brain":
            handler._send(200, ok_body("Мозг.", brain_status()))
        elif path == "/v1/ledger":
            handler._send(200, ok_body("Журнал.", resume()))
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
    found_revoke = re.fullmatch(rf"/v1/change-approvals/({_ID})/revoke", path)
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
    elif found_revoke:
        action = "revoke"
    elif path == "/v1/webinar/plan":
        action = "plan_webinar"
    elif path == "/v1/ledger":
        action = "ledger"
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
        elif action == "revoke":
            body = revoke_change(db, found_revoke.group(1), payload, key, actor)
        elif action == "plan_webinar":
            body = _webinar_action(payload)
        else:
            body = _ledger_action(payload) if action == "ledger" else rollback_change(db, found_rollback.group(1), payload, key, actor)
        handler._send(200, body)
    except KbError as exc:
        handler._send(exc.status, fail_body(exc))
    except ValueError as exc:
        handler._send(400, fail_body(KbError(400, "VALIDATION_REQUIRED", str(exc))))
    except Exception:
        handler._send(500, fail_body(KbError(500, "CONFLICT", "Не получилось выполнить действие.", "Повтори.")))
    finally:
        db.close()
    return True


def _webinar_action(payload: dict) -> dict:
    kind = str(payload.get("action") or "add")
    if kind == "add":
        return ok_body("Занятие поставлено.", {"lesson": add_lesson(payload)})
    if kind == "claim":
        item = claim(str(payload.get("id") or ""), str(payload.get("decision") or ""), payload.get("now"))
        return ok_body("Допуск записан.", {"lesson": item})
    if kind == "tick":
        return ok_body("Расписание.", {"lessons": tick(payload.get("now"))})
    raise ValueError("Не понял действие с занятием.")


def _ledger_action(payload: dict) -> dict:
    kind = str(payload.get("action") or "resume")
    if kind == "note":
        item = note(
            str(payload.get("id") or ""),
            str(payload.get("text") or ""),
            str(payload.get("reason") or ""),
            str(payload.get("doc_hash") or ""),
        )
        return ok_body("Шаг записан.", {"item": item})
    if kind == "close":
        item = close(str(payload.get("id") or ""), str(payload.get("evidence") or ""))
        return ok_body("Пункт закрыт доказательством.", {"item": item})
    return ok_body("Журнал.", resume())
