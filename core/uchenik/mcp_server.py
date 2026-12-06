from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from uchenik.kb.articles import list_articles, read_article
from uchenik.kb.proposals import list_proposals, read_proposal
from uchenik.learn import import_directory
from uchenik.store import connect, list_tasks, search
from uchenik.settings import load_public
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
    """Найти изученные фрагменты и записи энциклопедии. Модель не вызывается."""
    db = connect()
    try:
        hits = search(db, query)
        articles = list_articles(db, query, "", "", 8, None)["articles"]
    finally:
        db.close()
    compact = [
        {"id": item["id"], "title": item["title"], "kind": item["kind_label"], "source": item["source_label"], "version": item["version"]}
        for item in articles
    ]
    return {"model_called": False, "hits": hits, "articles": compact}


@mcp.tool()
def uchenik_read(knowledge_id: str, version: int = 0) -> dict:
    """Открыть одну запись энциклопедии с источником и версией. Модель не вызывается."""
    db = connect()
    try:
        article = read_article(db, knowledge_id, version or None)
    finally:
        db.close()
    return {
        "model_called": False,
        "id": article["id"],
        "version": article["version"],
        "title": article["title"],
        "source": article["source_label"],
        "body": article["body"],
        "uncertainty": article["uncertainty"],
        "links": [{"id": item["id"], "title": item["title"], "kind": item["kind_label"]} for item in article["links"]],
    }


@mcp.tool()
def uchenik_list_proposals() -> dict:
    """Список проектов. Одобрить отсюда нельзя."""
    db = connect()
    try:
        found = list_proposals(db, "", 20, 0)
    finally:
        db.close()
    return {"model_called": False, "proposals": found["proposals"]}


@mcp.tool()
def uchenik_get_proposal(proposal_id: str) -> dict:
    """Один проект: что изменится, откуда взялось, как откатить. Без одобрения."""
    db = connect()
    try:
        proposal = read_proposal(db, proposal_id)
    finally:
        db.close()
    proposal.pop("messages", None)
    proposal["model_called"] = False
    proposal["can_approve"] = False
    return proposal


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


@mcp.tool(name="поиск_в_знаниях")
def tool_poisk(query: str) -> dict:
    """Найти изученное и записи. Модель не вызывается."""
    return поиск_в_знаниях(query)


@mcp.tool(name="уроки_каталога")
def tool_uroki() -> dict:
    """Карточки уроков, которые уже лежат в Учёбе."""
    return уроки_каталога()


@mcp.tool(name="опись")
def tool_opis() -> dict:
    """Опись кабинета: уроки, материалы, минуты."""
    return опись()


@mcp.tool(name="выжимки")
def tool_vyzhimki() -> dict:
    """Расшифровки пройденных уроков и вебинара."""
    return выжимки()


@mcp.tool(name="предложения_агентам")
def tool_offers() -> dict:
    """Что из курса положить каждому агенту."""
    return предложения_агентам()


@mcp.tool(name="пройти_курс")
def tool_proiti(url: str) -> dict:
    """Открыть кабинет по адресу. Пароль человек вводит сам."""
    return пройти_курс(url)


@mcp.tool(name="вебинар_начать")
def tool_webinar_start() -> dict:
    """Начать слушать вебинар."""
    return вебинар_начать()


@mcp.tool(name="вебинар_закончить")
def tool_webinar_stop() -> dict:
    """Закончить вебинар и положить конспект в знания."""
    return вебинар_закончить()


def main() -> None:
    mcp.run(transport="stdio")
