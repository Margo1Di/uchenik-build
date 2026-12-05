from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from uchenik.learn import import_directory
from uchenik.store import connect, list_tasks, search
from uchenik.settings import load_public
from uchenik.telegram_bot import handle_phrase

mcp = FastMCP("uchenik")


@mcp.tool()
def uchenik_status() -> dict:
    """Состояние ядра: живые задачи и признак ключа, без секретов."""
    public = load_public()
    db = connect()
    try:
        tasks = list_tasks(db, limit=5)
    finally:
        db.close()
    return {
        "core": "running",
        "key_set": public["key_set"],
        "model": public["model"],
        "balance": public["balance"]["status"],
        "tasks": tasks,
        "model_calls_in_this_process": 0,
    }


@mcp.tool()
def uchenik_search(query: str) -> dict:
    """Найти изученные фрагменты. Модель не вызывается."""
    db = connect()
    try:
        hits = search(db, query)
    finally:
        db.close()
    return {"model_called": False, "hits": hits}


@mcp.tool()
def uchenik_submit_task(directory: str) -> dict:
    """Изучить папку с текстами. Возвращает номер задачи, не готовый пересказ."""
    db = connect()
    try:
        result = import_directory(db, directory)
    finally:
        db.close()
    return {
        "task_id": result["task_id"],
        "status": result["status"],
        "summary": result["summary"],
        "done": False if result["status"] == "running" else result["status"] == "completed",
    }


@mcp.tool()
def uchenik_telegram(phrase: str) -> dict:
    """Та же команда, что в окне и в Telegram. Модель не вызывается."""
    db = connect()
    try:
        result = handle_phrase(db, phrase, origin="окно", allow_model=False)
    finally:
        db.close()
    return {"task_id": result.get("task_id"), "summary": " ".join(result.get("replies") or []), "model_called": False}


def main() -> None:
    mcp.run(transport="stdio")
