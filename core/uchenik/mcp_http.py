"""Короткий MCP по HTTP только для уже проверенного локального запроса.

Тот же набор действий, что у stdio. Модель отсюда не вызывается.
"""

from __future__ import annotations

from uchenik.kb.articles import list_articles, read_article
from uchenik.kb.errors import KbError
from uchenik.kb.proposals import list_proposals, read_proposal
from uchenik.grants import import_grant
from uchenik.settings import load_public
from uchenik.store import connect, list_tasks, search
from uchenik.mcp_tools import (
    вебинар_закончить,
    вебинар_начать,
    выжимки,
    опись,
    пройти_курс,
    предложения_агентам,
    поиск_в_знаниях,
    уроки_каталога,
)
from uchenik.telegram_bot import handle_phrase


def handle(message: dict) -> dict:
    if not isinstance(message, dict):
        return _error(None, "Нужен объект JSON-RPC.")
    method = str(message.get("method") or "")
    ident = message.get("id")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    if method == "initialize":
        from uchenik import __version__

        return _result(ident, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "uchenik", "version": __version__}})
    if method == "tools/list":
        return _result(
            ident,
            {
                "tools": [
                    {"name": "uchenik_status", "description": "Состояние ядра без секретов.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "uchenik_search", "description": "Поиск по изученным текстам и энциклопедии.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
                    {"name": "uchenik_read", "description": "Открыть одну запись энциклопедии.", "inputSchema": {"type": "object", "properties": {"knowledge_id": {"type": "string"}, "version": {"type": "integer"}}, "required": ["knowledge_id"]}},
                    {"name": "uchenik_list_proposals", "description": "Список проектов без права одобрять.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "uchenik_get_proposal", "description": "Один проект без права одобрять.", "inputSchema": {"type": "object", "properties": {"proposal_id": {"type": "string"}}, "required": ["proposal_id"]}},
                    {"name": "uchenik_submit_task", "description": "Принять папку, которую человек уже выбрал в окне. Произвольный путь не принимается.", "inputSchema": {"type": "object", "properties": {"grant": {"type": "string"}}, "required": ["grant"]}},
                    {"name": "uchenik_telegram", "description": "Та же команда, что в окне и в Telegram: изучить выбранный канал, сохранить текст, напомнить о практике. Модель не вызывается.", "inputSchema": {"type": "object", "properties": {"phrase": {"type": "string"}}, "required": ["phrase"]}},
                    {"name": "поиск_в_знаниях", "description": "Найти изученное и записи.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
                    {"name": "уроки_каталога", "description": "Карточки уроков в Учёбе.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "опись", "description": "Опись кабинета.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "выжимки", "description": "Расшифровки уроков.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "предложения_агентам", "description": "Предложения по агентам.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "пройти_курс", "description": "Открыть кабинет. Пароль вводит человек.", "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
                    {"name": "вебинар_начать", "description": "Начать вебинар.", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "вебинар_закончить", "description": "Закончить вебинар.", "inputSchema": {"type": "object", "properties": {}}},
                ]
            },
        )
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = _call(name, arguments)
        except (OSError, ValueError, KbError) as exc:
            message = exc.detail if isinstance(exc, KbError) else exc.__class__.__name__
            return _error(ident, message)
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
            query = str(arguments.get("query") or "")
            hits = search(db, query)
            articles = list_articles(db, query, "", "", 8, None)["articles"]
        finally:
            db.close()
        compact = [
            {"id": item["id"], "title": item["title"], "kind": item["kind_label"], "source": item["source_label"], "version": item["version"]}
            for item in articles
        ]
        return {"model_called": False, "hits": hits, "articles": compact}
    if name == "uchenik_read":
        db = connect()
        try:
            version = arguments.get("version") or None
            article = read_article(db, str(arguments.get("knowledge_id") or ""), version if isinstance(version, int) and version else None)
        finally:
            db.close()
        return {
            "model_called": False,
            "id": article["id"],
            "version": article["version"],
            "title": article["title"],
            "source": article["source_label"],
            "body": article["body"],
            "links": [{"id": item["id"], "title": item["title"], "kind": item["kind_label"]} for item in article["links"]],
        }
    if name == "uchenik_list_proposals":
        db = connect()
        try:
            found = list_proposals(db, "", 20, 0)
        finally:
            db.close()
        return {"model_called": False, "proposals": found["proposals"], "can_approve": False}
    if name == "uchenik_get_proposal":
        db = connect()
        try:
            proposal = read_proposal(db, str(arguments.get("proposal_id") or ""))
        finally:
            db.close()
        proposal["model_called"] = False
        proposal["can_approve"] = False
        return proposal
    if name == "uchenik_submit_task":
        if any(key in arguments for key in ("directory", "path", "folder")):
            return {
                "task_id": None,
                "status": "failed",
                "summary": "Папку выбирают в окне Ученика. Произвольный путь не принимается.",
            }
        db = connect()
        try:
            result = import_grant(db, str(arguments.get("grant") or ""))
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
    if name == "поиск_в_знаниях":
        return поиск_в_знаниях(str(arguments.get("query") or ""))
    if name == "уроки_каталога":
        return уроки_каталога()
    if name == "опись":
        return опись()
    if name == "выжимки":
        return выжимки()
    if name == "предложения_агентам":
        return предложения_агентам()
    if name == "пройти_курс":
        return пройти_курс(str(arguments.get("url") or ""))
    if name == "вебинар_начать":
        return вебинар_начать()
    if name == "вебинар_закончить":
        return вебинар_закончить()
    raise ValueError("tool")


def _text(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False)


def _result(ident, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32600, "message": message}}
