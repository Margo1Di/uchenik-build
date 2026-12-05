"""Короткий MCP по HTTP только для уже проверенного локального запроса.

Тот же набор действий, что у stdio. Модель отсюда не вызывается.
"""

from __future__ import annotations

from uchenik.learn import import_directory
from uchenik.settings import load_public
from uchenik.store import connect, list_tasks, search
from uchenik.telegram_bot import handle_phrase


def handle(message: dict) -> dict:
    if not isinstance(message, dict):
        return _error(None, "Нужен объект JSON-RPC.")
    method = str(message.get("method") or "")
    ident = message.get("id")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    if method == "initialize":
        return _result(ident, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "uchenik", "version": "0.1.5"}})
    if method == "tools/list":
        return _result(
            ident,
            {
                "tools": [
                    {"name": "uchenik_status", "description": "Состояние ядра без секретов.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "uchenik_search", "description": "Поиск по изученным текстам.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
                    {"name": "uchenik_submit_task", "description": "Принять папку текстов. Возвращает номер задачи.", "inputSchema": {"type": "object", "properties": {"directory": {"type": "string"}}, "required": ["directory"]}},
                    {"name": "uchenik_telegram", "description": "Та же команда, что в окне и в Telegram: изучить выбранный канал, сохранить текст, напомнить о практике. Модель не вызывается.", "inputSchema": {"type": "object", "properties": {"phrase": {"type": "string"}}, "required": ["phrase"]}},
                ]
            },
        )
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = _call(name, arguments)
        except (OSError, ValueError) as exc:
            return _error(ident, exc.__class__.__name__)
        return _result(ident, {"content": [{"type": "text", "text": _text(payload)}], "isError": False})
    if method.startswith("notifications/"):
        return {}
    return _error(ident, "Нет такого метода.")


def _call(name: str, arguments: dict) -> dict:
    if name == "uchenik_status":
        public = load_public()
        db = connect()
        try:
            tasks = list_tasks(db, limit=5)
        finally:
            db.close()
        return {"core": "running", "key_set": public["key_set"], "model": public["model"], "tasks": tasks}
    if name == "uchenik_search":
        db = connect()
        try:
            hits = search(db, str(arguments.get("query") or ""))
        finally:
            db.close()
        return {"model_called": False, "hits": hits}
    if name == "uchenik_submit_task":
        db = connect()
        try:
            result = import_directory(db, str(arguments.get("directory") or ""))
        finally:
            db.close()
        return {"task_id": result["task_id"], "status": result["status"], "summary": result["summary"]}
    if name == "uchenik_telegram":
        db = connect()
        try:
            result = handle_phrase(db, str(arguments.get("phrase") or ""), origin="окно", allow_model=False)
        finally:
            db.close()
        return {"task_id": result.get("task_id"), "summary": " ".join(result.get("replies") or []), "model_called": False}
    raise ValueError("tool")


def _text(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False)


def _result(ident, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32600, "message": message}}
