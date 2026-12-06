"""Проверка уведомления. Канал окна — это ответ в само окно, не системный тост."""

from __future__ import annotations

from uchenik.kb.errors import KbError
from uchenik.lifecycle import append_event
from uchenik.store import connect


def test_channel(channel: str) -> dict:
    name = " ".join(str(channel or "").split())
    if name != "window":
        raise KbError(
            503,
            "TOOL_UNAVAILABLE",
            "Такого канала уведомлений нет.",
            "Проверь окно Ученика.",
        )
    db = connect()
    try:
        seq = append_event(db, "notifications", "notification.tested", {"channel": "window"})
    finally:
        db.close()
    return {
        "schema_version": 1,
        "status": "ok",
        "summary": "Окно получило проверку.",
        "channel": "window",
        "event_seq": seq,
        "model_called": False,
    }
