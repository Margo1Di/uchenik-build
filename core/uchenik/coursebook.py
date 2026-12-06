"""Курс: права до чтения, опись уроков, плеер без скачивания.

Решение владелицы: школа открывается в уже установленном Chrome или Edge.
Видео плеера не скачивается. Закрытый урок не обходится.
"""

from __future__ import annotations

import json
import re
import uuid

from uchenik.kb.errors import KbError, ok_body
from uchenik.kb.ops import human_only, mutate, only
from uchenik.store import now

EFFECTS = {"metadata", "read", "capture", "retain", "infer", "external_model", "derived", "share"}
_LOCKED = re.compile(r"закрыт|стоп-урок|стоп урок|недоступ|откроется", re.IGNORECASE)
_LESSON = re.compile(r"(lesson|lecture|module|lektion|/step/|урок|занят|лекци|модул)", re.IGNORECASE)
_SAFETY = 500


def grant_rights(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"source_scope", "effects", "purpose", "evidence_refs", "expires_at"})
    scope = payload.get("source_scope")
    if not isinstance(scope, dict):
        raise KbError(400, "VALIDATION_REQUIRED", "Нужно указать, к какой школе относится разрешение.")
    only(scope, {"origin", "source_ids", "lesson_ids"})
    origin = _origin(str(scope.get("origin") or ""))
    effects = payload.get("effects")
    if not isinstance(effects, list) or not effects or any(item not in EFFECTS for item in effects):
        raise KbError(400, "VALIDATION_REQUIRED", "Разрешение записано непонятно.", "Отметь, что именно можно делать с материалом.")
    purpose = str(payload.get("purpose") or "").strip()
    if not purpose:
        raise KbError(400, "VALIDATION_REQUIRED", "Напиши, зачем нужно это разрешение.")

    def work():
        public_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO learning_rights(id, origin, effects_json, purpose, revoked, version, created_utc)
            VALUES (?,?,?,?,0,1,?)
            """,
            (public_id, origin, json.dumps(effects, ensure_ascii=False), purpose[:1000], now()),
        )
        data = {"id": public_id, "origin": origin, "effects": effects, "revoked": False, "version": 1}
        return ok_body("Разрешение записано. Уроки ещё не читались.", data, entity_id=public_id, version=1)

    return mutate(db, "rights.grant:" + origin, key, payload, work)


def create_source(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"type", "origin", "title"})
    origin = _origin(str(payload.get("origin") or ""))
    kind = str(payload.get("type") or "")
    if kind not in {"browser", "file", "meeting"}:
        raise KbError(400, "VALIDATION_REQUIRED", "Такой тип источника не понимаю.")
    title = str(payload.get("title") or "Школа").strip()[:300] or "Школа"

    def work():
        public_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO learning_sources(id, origin, title, type, state, version, created_utc)
            VALUES (?,?,?,?, 'draft', 1, ?)
            """,
            (public_id, origin, title, kind, now()),
        )
        return ok_body(
            "Источник записан. Содержимое не читалось.",
            {"id": public_id, "origin": origin, "title": title, "state": "draft", "version": 1},
            entity_id=public_id,
            version=1,
        )

    return mutate(db, "source.create:" + origin, key, payload, work)


def create_plan(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"source_id", "lesson_ids", "scope_id", "context_id"})
    lesson_ids = payload.get("lesson_ids")
    if not isinstance(lesson_ids, list) or not lesson_ids or len(lesson_ids) > _SAFETY:
        raise KbError(400, "VALIDATION_REQUIRED", "Выбери уроки списком.")
    if any(not isinstance(item, str) or len(item) > 200 for item in lesson_ids):
        raise KbError(400, "VALIDATION_REQUIRED", "Номер урока записан непонятно.")

    def work():
        source = db.execute("SELECT * FROM learning_sources WHERE id=?", (str(payload.get("source_id") or ""),)).fetchone()
        if source is None:
            raise KbError(404, "NOT_FOUND", "Такой школы нет.")
        public_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO learning_plans(id, source_id, lesson_ids_json, version, created_utc)
            VALUES (?,?,?,1,?)
            """,
            (public_id, source["id"], json.dumps(lesson_ids, ensure_ascii=False), now()),
        )
        return ok_body(
            "Уроки выбраны. Остальные не открываю.",
            {"id": public_id, "source_id": source["id"], "lesson_ids": lesson_ids, "version": 1},
            entity_id=public_id,
            version=1,
        )

    return mutate(db, "plan.create:" + str(payload.get("source_id") or ""), key, payload, work)


def judge_streams(session_id: str, *, allowed: bool, hearing: bool, seeing: bool) -> dict:
    if not allowed:
        raise KbError(403, "PERMISSION_REQUIRED", "Нет разрешения снимать занятие.")
    if not hearing and not seeing:
        raise KbError(409, "CAPTURE_GAP", "Потоки ещё не идут. Занятие не считаю начатым.")
    return {"session_id": session_id, "hear": hearing, "see": seeing, "model_called": False}


def preflight_session(db, session_id: str) -> dict:
    source = db.execute("SELECT * FROM learning_sources WHERE id=?", (session_id,)).fetchone()
    if source is None:
        raise KbError(404, "NOT_FOUND", "Такого занятия нет.")
    rights = rights_for(db, source["origin"])
    allowed = bool(rights and "capture" in set(rights.get("effects") or []))
    from uchenik.capture import status as capture_status
    from uchenik.loopback import sound_status

    hearing = bool(sound_status().get("hear"))
    try:
        seeing = bool(capture_status().get("running"))
    except Exception:
        seeing = False
    data = judge_streams(session_id, allowed=allowed, hearing=hearing, seeing=seeing)
    return ok_body("Потоки проверены.", data, entity_id=session_id, version=1)


def rights_for(db, origin: str) -> dict | None:
    try:
        key = _origin(origin)
    except KbError:
        return None
    row = db.execute(
        "SELECT * FROM learning_rights WHERE origin=? AND revoked=0 ORDER BY created_utc DESC LIMIT 1",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "origin": row["origin"], "effects": json.loads(row["effects_json"]), "revoked": False}


def lesson_coverage(db, lesson_id: str) -> dict:
    row = db.execute("SELECT * FROM learning_lessons WHERE id=?", (lesson_id,)).fetchone()
    if row is None:
        raise KbError(404, "NOT_FOUND", "Такого урока в описи нет.")
    coverage = json.loads(row["coverage_json"])
    coverage["id"] = row["id"]
    coverage["title"] = row["title"]
    coverage["state"] = row["state"]
    return coverage


def discover(origin: str, anchors: list) -> dict:
    """Все уроки со страницы. Предел 12 снят. Сверх безопасного предела остаются неизвестными."""
    found = []
    seen = set()
    locked = []
    for anchor in anchors or []:
        if not isinstance(anchor, dict):
            continue
        href = str(anchor.get("href") or "").split("#", 1)[0]
        text = " ".join(str(anchor.get("text") or "").split())
        if not href or href in seen:
            continue
        if not (_LESSON.search(href) or _LESSON.search(text)):
            continue
        seen.add(href)
        item = {"id": str(len(found) + 1), "url": href, "title": text[:180] or f"Урок {len(found) + 1}", "locked": bool(_LOCKED.search(text))}
        if len(found) >= _SAFETY:
            locked.append({**item, "state": "unknown", "reason": "Список длиннее безопасного предела. Это не конец курса."})
            continue
        found.append(item)
    return {"origin": origin, "lessons": found, "unknown": locked}


def walk(session, rights: dict | None, anchors: list, *, selected: list[str] | None = None, previous: list[dict] | None = None) -> dict:
    """Собрать урок. Без права read страницы уроков не открываются и видео не скачивается."""
    if not rights or rights.get("revoked") or "read" not in set(rights.get("effects") or []):
        inventory = discover("", anchors)
        lessons = [_shell(item, "not_collected", "Нет разрешения читать уроки.") for item in inventory["lessons"]]
        lessons.extend(inventory["unknown"])
        return _result("blocked", "Сначала нужно разрешение на чтение. Уроки не открываю и видео не скачиваю.", lessons, session)
    done = {item.get("url"): item for item in (previous or []) if item.get("state") == "covered"}
    inventory = discover("", anchors)
    lessons = []
    try:
        for item in inventory["lessons"]:
            if selected is not None and item["id"] not in selected and item["url"] not in selected:
                lessons.append(_shell(item, "not_collected", "Урок не выбран."))
                continue
            if item["url"] in done:
                lessons.append(done[item["url"]])
                continue
            if item["locked"]:
                lessons.append(_shell(item, "locked", "Урок закрыт. Не обхожу ограничение школы."))
                continue
            session.goto(item["url"])
            snap = session.snap() or {}
            if snap.get("locked") or _LOCKED.search(str(snap.get("text") or "")):
                lessons.append(_shell(item, "locked", "На странице урок закрыт или просит вход. Дальше не иду."))
                continue
            player = _player(session.player() if "capture" in set(rights.get("effects") or []) or "read" in set(rights.get("effects") or []) else {})
            title = str(snap.get("title") or item["title"])[:180]
            lesson = {
                "id": item["id"],
                "url": item["url"],
                "title": title,
                "state": "covered" if player["state"] == "covered" or player["state"] == "absent" else "partial",
                "minute": player["minute"],
                "downloaded": False,
                "parts": [
                    {"type": "page", "state": "covered"},
                    player,
                ],
                "reason": "",
            }
            if player["state"] not in {"covered", "absent"}:
                lesson["state"] = "partial"
                lesson["reason"] = "Плеер открыт, но запись целиком не покрыта. Видео не скачиваю."
            lessons.append(lesson)
        lessons.extend(inventory["unknown"])
    except Exception as exc:
        return _result("failed", stop_reason(exc), lessons, session)
    status, summary = _status(lessons)
    return _result(status, summary, lessons, session)


def stop_reason(exc: BaseException) -> str:
    text = " ".join(str(exc).split()) or type(exc).__name__
    text = re.sub(r"(?i)\b(token|password|secret|cookie|authorization)\b\s*[:=]\s*\S+", r"\1: ***", text)
    return "Остановился: " + text[:300]


def save_lessons(db, origin: str, lessons: list[dict]) -> None:
    for lesson in lessons:
        db.execute("DELETE FROM learning_lessons WHERE id=?", (str(lesson.get("id") or ""),))
        db.execute(
            """
            INSERT INTO learning_lessons(id, origin, title, url, state, coverage_json, position)
            VALUES (?,?,?,?,?,?,?)
            """,
            (
                str(lesson.get("id") or uuid.uuid4()),
                origin,
                str(lesson.get("title") or "")[:180],
                str(lesson.get("url") or ""),
                str(lesson.get("state") or "unknown"),
                json.dumps(lesson, ensure_ascii=False),
                int(lesson.get("id") or 0) if str(lesson.get("id") or "").isdigit() else 0,
            ),
        )


def _player(raw: dict | None) -> dict:
    data = raw or {}
    if not data.get("present"):
        return {"type": "player", "state": "absent", "minute": "", "downloaded": False, "ranges": []}
    duration = data.get("duration")
    ranges = data.get("ranges") if isinstance(data.get("ranges"), list) else []
    current = float(data.get("current") or 0)
    covered = False
    if isinstance(duration, (int, float)) and duration > 0 and ranges:
        covered = abs(float(ranges[-1][1]) - float(duration)) < 1
    return {
        "type": "player",
        "state": "covered" if covered else "partial",
        "minute": _minute(current),
        "downloaded": False,
        "ranges": ranges,
    }


def _minute(seconds: float) -> str:
    whole = max(0, int(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


def _shell(item: dict, state: str, reason: str) -> dict:
    return {
        "id": item["id"],
        "url": item.get("url") or "",
        "title": item.get("title") or "",
        "state": state,
        "minute": "",
        "downloaded": False,
        "parts": [],
        "reason": item.get("reason") or reason,
    }


def _status(lessons: list[dict]) -> tuple[str, str]:
    if not lessons:
        return "blocked", "Уроки на странице не нашлись."
    states = [item.get("state") for item in lessons]
    if any(item in {"unknown", "locked", "not_collected", "partial"} for item in states):
        names = [item.get("title") or item.get("id") for item in lessons if item.get("state") != "covered"]
        return "partial", "Курс не завершён: " + "; ".join(str(name) for name in names[:8])
    return "completed", f"Покрыты все найденные уроки: {len(lessons)}. Видео не скачивалось."


def _result(status: str, summary: str, lessons: list[dict], session) -> dict:
    return {
        "status": status,
        "summary": summary,
        "lessons": lessons,
        "coverage": {"status": status, "known": len(lessons), "unknown": sum(1 for item in lessons if item.get("state") == "unknown")},
        "goto_count": len(getattr(session, "gotos", []) or []),
        "downloaded": False,
    }


def _origin(value: str) -> str:
    text = value.strip()
    if not text.startswith("https://") or len(text) > 300 or " " in text:
        raise KbError(400, "VALIDATION_REQUIRED", "Нужна обычная ссылка на школу.")
    return text.split("?", 1)[0]
