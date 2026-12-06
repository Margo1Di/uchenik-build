"""Действия MCP. Одинаковые у stdio и у локального HTTP. Модель не вызывается сама."""

from __future__ import annotations

from uchenik.kb.articles import list_articles
from uchenik.store import connect, search


def поиск_в_знаниях(query: str) -> dict:
    db = connect()
    try:
        hits = search(db, query)
        articles = list_articles(db, query, "", "", 8, None)["articles"]
    finally:
        db.close()
    compact = [
        {
            "id": item["id"],
            "title": item["title"],
            "kind": item["kind_label"],
            "source": item["source_label"],
            "version": item["version"],
        }
        for item in articles
    ]
    return {"model_called": False, "hits": hits, "articles": compact}


def уроки_каталога() -> dict:
    from uchenik.program import catalog

    lessons = []
    for item in catalog().get("lessons") or []:
        if not isinstance(item, dict):
            continue
        lessons.append(
            {
                "id": item.get("id"),
                "title": item.get("title"),
                "ready": bool(item.get("ready")),
            }
        )
    return {"model_called": False, "lessons": lessons}


def опись() -> dict:
    from uchenik.kurs import view

    found = view()
    rows = [
        {
            "id": item.get("id"),
            "title": item.get("title"),
            "minute": item.get("minute"),
            "url": item.get("url"),
            "materials": item.get("materials") or [],
        }
        for item in found.get("lessons") or []
    ]
    return {"model_called": False, "summary": found.get("summary") or "", "lessons": rows}


def выжимки() -> dict:
    from uchenik.kurs import view

    found = view()
    rows = [
        {
            "title": item.get("title"),
            "minute": item.get("minute"),
            "transcript": item.get("transcript") or "",
            "url": item.get("url"),
        }
        for item in found.get("lessons") or []
    ]
    return {"model_called": False, "lessons": rows}


def предложения_агентам() -> dict:
    from uchenik.kurs import view

    found = view()
    return {"model_called": False, "offers": found.get("offers") or []}


def пройти_курс(url: str) -> dict:
    from uchenik.kurs import open_cabinet

    found = open_cabinet(url)
    return {"model_called": False, "status": found.get("status"), "summary": found.get("summary") or ""}


def вебинар_начать() -> dict:
    from uchenik.loopback import start_listen

    status = start_listen()
    return {"model_called": False, "summary": status.get("label") or "Вебинар начат.", "source": status.get("source")}


def вебинар_закончить() -> dict:
    from uchenik.program import finish_webinar

    db = connect()
    try:
        result = finish_webinar(db, "")
    finally:
        db.close()
    return {"model_called": False, "summary": result.get("summary") or "Конспект лежит в знаниях."}
