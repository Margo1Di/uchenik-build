"""MCP-процесс клиента говорит с уже запущенным ядром и свою базу не открывает."""

from __future__ import annotations

import json
from urllib import error, request

from mcp.server.fastmcp import FastMCP

from uchenik.auth import token_for
from uchenik.lifecycle import read_instance

mcp = FastMCP("uchenik")
_OFFLINE = "Ядро Ученика не запущено. Откройте программу. Окно потом можно закрыть."


def kernel_call(name: str, arguments: dict | None = None) -> dict:
    found = read_instance()
    port = found.get("port")
    if not isinstance(port, int):
        raise OSError(_OFFLINE)
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
    ).encode("utf-8")
    call = request.Request(
        f"http://127.0.0.1:{port}/mcp",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token_for("machine"),
            "Host": "127.0.0.1",
        },
    )
    try:
        with request.urlopen(call, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except error.URLError as exc:
        raise OSError(_OFFLINE) from exc
    if not isinstance(payload, dict) or payload.get("error"):
        message = ""
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            message = str(payload["error"].get("message") or "")
        raise OSError(message or _OFFLINE)
    text = payload["result"]["content"][0]["text"]
    found_body = json.loads(text)
    return found_body if isinstance(found_body, dict) else {"summary": text}


def _safe(name: str, arguments: dict | None = None) -> dict:
    try:
        return kernel_call(name, arguments)
    except OSError as exc:
        return {"status": "blocked", "summary": str(exc) or _OFFLINE, "model_called": False}


@mcp.tool()
def uchenik_status() -> dict:
    """Состояние ядра: живые задачи и признак ключа, без секретов."""
    return _safe("uchenik_status")


@mcp.tool()
def uchenik_search(query: str) -> dict:
    """Найти изученные фрагменты и записи энциклопедии. Модель не вызывается."""
    return _safe("uchenik_search", {"query": query})


@mcp.tool()
def uchenik_read(knowledge_id: str, version: int = 0) -> dict:
    """Открыть одну запись энциклопедии с источником и версией. Модель не вызывается."""
    return _safe("uchenik_read", {"knowledge_id": knowledge_id, "version": version})


@mcp.tool()
def uchenik_list_proposals() -> dict:
    """Список проектов. Одобрить отсюда нельзя."""
    return _safe("uchenik_list_proposals")


@mcp.tool()
def uchenik_get_proposal(proposal_id: str) -> dict:
    """Один проект: что изменится, откуда взялось, как откатить. Без одобрения."""
    return _safe("uchenik_get_proposal", {"proposal_id": proposal_id})


@mcp.tool()
def uchenik_submit_task(grant: str = "") -> dict:
    """Изучить папку, которую человек уже выбрал в окне. Произвольный путь не принимается."""
    return _safe("uchenik_submit_task", {"grant": grant})


@mcp.tool()
def uchenik_telegram(phrase: str) -> dict:
    """Та же команда, что в окне и в Telegram. Модель не вызывается."""
    return _safe("uchenik_telegram", {"phrase": phrase})


@mcp.tool(name="поиск_в_знаниях")
def tool_poisk(query: str) -> dict:
    """Найти изученное и записи. Модель не вызывается."""
    return _safe("поиск_в_знаниях", {"query": query})


@mcp.tool(name="уроки_каталога")
def tool_uroki() -> dict:
    """Карточки уроков, которые уже лежат в Учёбе."""
    return _safe("уроки_каталога")


@mcp.tool(name="опись")
def tool_opis() -> dict:
    """Опись кабинета: уроки, материалы, минуты."""
    return _safe("опись")


@mcp.tool(name="выжимки")
def tool_vyzhimki() -> dict:
    """Расшифровки пройденных уроков и вебинара."""
    return _safe("выжимки")


@mcp.tool(name="предложения_агентам")
def tool_offers() -> dict:
    """Что из курса положить каждому агенту."""
    return _safe("предложения_агентам")


@mcp.tool(name="пройти_курс")
def tool_proiti(url: str) -> dict:
    """Открыть кабинет по адресу. Пароль человек вводит сам."""
    return _safe("пройти_курс", {"url": url})


@mcp.tool(name="вебинар_начать")
def tool_webinar_start() -> dict:
    """Начать слушать вебинар."""
    return _safe("вебинар_начать")


@mcp.tool(name="вебинар_закончить")
def tool_webinar_stop() -> dict:
    """Закончить вебинар и положить конспект в знания."""
    return _safe("вебинар_закончить")


def main() -> None:
    mcp.run(transport="stdio")
