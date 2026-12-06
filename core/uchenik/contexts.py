"""Отдельный контекст диалога. Повтор того же ключа не создаёт второй."""

from __future__ import annotations

import hashlib
import json
import uuid

from uchenik.kb.errors import KbError
from uchenik.lifecycle import append_event
from uchenik.mcp_tasks import _refs
from uchenik.store import connect, now

_ALLOWED = {"title", "source_refs"}


def create_context(payload: dict, key: str) -> tuple[int, dict]:
    extra = set(payload) - _ALLOWED
    if extra:
        raise KbError(400, "VALIDATION_REQUIRED", "В запросе лишнее поле.", "Оставь название и ссылки.")
    title = payload.get("title")
    if title is None:
        title = ""
    if not isinstance(title, str):
        raise KbError(400, "VALIDATION_REQUIRED", "Название должно быть текстом.", "Напиши короткое название.")
    title = " ".join(title.split())[:200]
    try:
        refs = _refs(payload.get("source_refs"))
    except KbError as exc:
        if exc.code == "FORBIDDEN":
            raise KbError(403, "SOURCE_FORBIDDEN", exc.detail, exc.next_action) from exc
        raise
    token = str(key or "").strip()
    try:
        token = str(uuid.UUID(token))
    except ValueError as exc:
        raise KbError(400, "VALIDATION_REQUIRED", "Нужен ключ повтора.", "Повтори запрос с новым ключом.") from exc
    body = {
        "title": title,
        "source_refs": refs,
    }
    digest = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT payload_sha, response_json FROM kb_idempotency WHERE operation=? AND key=?",
            ("context.create", token),
        ).fetchone()
        if row:
            db.rollback()
            if row["payload_sha"] != digest:
                raise KbError(409, "CONFLICT", "Этот повтор уже относится к другому контексту.", "Начни контекст заново.")
            saved = json.loads(row["response_json"])
            return 200, saved
        context_id = str(uuid.uuid4())
        stamp = now()
        db.execute(
            "INSERT INTO contexts(id, title, source_refs, version, created_utc) VALUES (?,?,?,?,?)",
            (context_id, title, json.dumps(refs, ensure_ascii=False), 1, stamp),
        )
        saved = {
            "schema_version": 1,
            "status": "ok",
            "entity_id": context_id,
            "context_id": context_id,
            "version": 1,
            "summary": "Контекст создан.",
            "data": body,
            "error": None,
            "model_called": False,
        }
        db.execute(
            "INSERT INTO kb_idempotency(operation, key, payload_sha, response_json, created_utc) VALUES (?,?,?,?,?)",
            ("context.create", token, digest, json.dumps(saved, ensure_ascii=False), stamp),
        )
        append_event(db, "contexts", "context.created", {"context_id": context_id, "title": title}, commit=False)
        db.commit()
        from uchenik.events import wake

        wake()
        return 201, saved
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
