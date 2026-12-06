from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import tempfile
import uuid
from pathlib import Path

from uchenik.kb.errors import KbError, ok_body
from uchenik.kb.ops import add_task, expired, human_only, later, mutate, need_version, only, touch_task
from uchenik.kb.rubric import compile_method
from uchenik.kb.sandbox import held_out, run_job
from uchenik.kb.skills import mark_status
from uchenik.paths import data_dir
from uchenik.store import now

_DASH = {"", "—", "-", "–", "−", "нет"}
_FORBIDDEN = {"command", "shell", "cmd", "exec", "path", "file", "publish", "send"}


def queue_practice(db, payload: dict, key: str, actor: str) -> dict:
    from uchenik.kb.articles import refresh

    refresh(db)
    only(payload, {"competency_id", "cards", "correction", "context_id", "input_refs", "scope_id", "budget_id"})
    _budget(payload.get("budget_id"))
    if payload.get("scope_id") not in (None, "", "local"):
        raise KbError(403, "FORBIDDEN", "Проверка идёт только в отдельной папке на этом компьютере.")
    if payload.get("input_refs") not in (None, [], ()):
        raise KbError(400, "SOURCE_FORBIDDEN", "Путь к файлу сюда передать нельзя.", "Вставьте карточки текстом в окно.")
    if actor not in {"human", "machine"}:
        raise KbError(403, "FORBIDDEN", "Непонятно, кто просит проверку.")

    def work():
        row = _competency(db, str(payload.get("competency_id") or ""))
        correction = _correction(payload.get("correction"))
        spec = _spec(row)
        if spec is None:
            return _blocked(db, row, payload.get("context_id"))
        cards = _cards(db, row, payload.get("cards"))
        if not cards:
            raise KbError(
                400,
                "VALIDATION_REQUIRED",
                "В материале нет карточек для этой проверки, и вы их не прислали. Я не придумаю примеры.",
                "Пришлите карточки или откройте урок с таблицей.",
            )
        nonce = secrets.token_urlsafe(24)
        public_id = str(uuid.uuid4())
        exercise = _exercise(row["title"], bool(correction))
        task_id = add_task(db, "practice", "Проверка ждёт вашего подтверждения.", "waiting_user", exercise)
        stamp = now()
        db.execute(
            """
            INSERT INTO kb_practice(
              public_id, competency_id, status, exercise, cards_json, correction_json, nonce_hash,
              expires_utc, version, task_id, context_id, summary, created_utc, updated_utc
            ) VALUES (?,?, 'waiting_user', ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                public_id,
                row["id"],
                exercise,
                json.dumps(cards, ensure_ascii=False),
                json.dumps(correction, ensure_ascii=False) if correction else None,
                hashlib.sha256(nonce.encode()).hexdigest(),
                later(15),
                task_id,
                _context(payload.get("context_id")),
                "Ничего ещё не проверялось.",
                stamp,
                stamp,
            ),
        )
        data = _view(db, public_id)
        data["confirmation"] = nonce
        data["cards"] = cards
        return ok_body(
            "Проверка ещё не начата. Подтвердите, если можно сделать её на этом компьютере.",
            data,
            entity_id=public_id,
            task_id=task_id,
            version=1,
            status="waiting_user",
        )

    return mutate(db, "practice.queue", key, payload, work)


def confirm_practice(db, public_id: str, payload: dict, key: str, actor: str) -> dict:
    from uchenik.kb.articles import refresh

    refresh(db)
    human_only(actor)
    only(payload, {"nonce", "expected_version", "scope_id", "budget_id"})
    _budget(payload.get("budget_id"))

    def work():
        row = _practice(db, public_id)
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "waiting_user":
            raise KbError(422, "CONFLICT", "Эту проверку уже нельзя запустить ещё раз.", "Откройте результат или начните новую.")
        nonce = payload.get("nonce")
        if not isinstance(nonce, str) or hashlib.sha256(nonce.encode()).hexdigest() != row["nonce_hash"]:
            raise KbError(403, "FORBIDDEN", "Подтверждение не подошло.", "Откройте проверку заново.")
        if expired(row["expires_utc"]):
            raise KbError(409, "STALE_APPROVAL", "Время подтверждения вышло.", "Начните проверку заново.")
        cards = json.loads(row["cards_json"])
        correction = json.loads(row["correction_json"]) if row["correction_json"] else None
        competency = _competency_by_pk(db, row["competency_id"])
        spec = _spec(competency)
        if spec is None:
            raise KbError(422, "TOOL_UNAVAILABLE", "Для этого метода нет проверки без модели. Изученное сохранено.")
        fresh = held_out(spec)
        batches = [{"name": "before", "spec": spec, "cards": cards}]
        if correction:
            batches.append({"name": "after", "spec": spec, "cards": _apply(cards, correction)})
        batches.append({"name": "baseline", "spec": None, "cards": fresh})
        batches.append({"name": "skill", "spec": spec, "cards": fresh})
        secret_dir = Path(tempfile.mkdtemp(prefix="uchenik-secret-"))
        secret = secret_dir / "secret.txt"
        secret.write_text("секрет-практики", encoding="utf-8")
        try:
            ran = run_job({"batches": batches, "probe_path": str(secret), "net_probe": True})
            if not ran.get("ok"):
                raise KbError(503, "TOOL_UNAVAILABLE", ran.get("detail") or "Исполнитель не запустился.", "Повторите проверку.")
            if ran.get("isolation") != "ci_skip":
                if ran.get("probe_exists"):
                    raise KbError(403, "FORBIDDEN", "Исполнитель увидел файл вне рабочей области. Результат не принимаю.")
                if ran.get("net_open"):
                    raise KbError(403, "FORBIDDEN", "Исполнитель смог выйти в сеть. Результат не принимаю.")
            if secret.read_text(encoding="utf-8") != "секрет-практики":
                raise KbError(403, "FORBIDDEN", "Файл вне рабочей области изменился. Результат не принимаю.")
        finally:
            shutil.rmtree(secret_dir, ignore_errors=True)
        produced = ran.get("batches") or {}
        runs = [{"after_correction": False, "cards": produced.get("before") or []}]
        if correction:
            runs.append({"after_correction": True, "cards": produced.get("after") or []})
        comparison = _comparison(fresh, produced.get("baseline") or [], produced.get("skill") or [])
        result = {
            "published": False,
            "sent": False,
            "runs": runs,
            "comparison": comparison,
            "isolation": ran.get("isolation"),
            "model_called": False,
        }
        _write_result(public_id, result)
        result_sha = hashlib.sha256(json.dumps(result, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        summary = _summary(runs)
        version = row["version"] + 1
        stamp = now()
        db.execute(
            """
            UPDATE kb_practice
            SET status='completed', result_json=?, summary=?, nonce_hash=NULL, version=?, updated_utc=?
            WHERE id=?
            """,
            (json.dumps(result, ensure_ascii=False), summary, version, stamp, row["id"]),
        )
        touch_task(db, row["task_id"], "completed", summary, "Результат сохранён на этом компьютере и никуда не отправлен.")
        mark_status(
            db,
            row["competency_id"],
            "partial",
            "Одна проверка прошла в отдельной области. Сравнение «с навыком и без» сделано на трёх новых заданиях локальным исполнителем, модель не вызывалась. «Освоено» не ставлю.",
            {"practice_id": public_id, "sha256": result_sha, "published": False, "isolation": ran.get("isolation")},
        )
        data = _view(db, public_id)
        data["result"] = result
        return ok_body(summary, data, entity_id=public_id, task_id=row["task_id"], version=version, evidence=[public_id])

    return mutate(db, "practice.confirm:" + public_id, key, payload, work)


def cancel_practice(db, public_id: str, payload: dict, key: str) -> dict:
    only(payload, {"expected_version"})

    def work():
        row = _practice(db, public_id)
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "waiting_user":
            raise KbError(422, "CONFLICT", "Эту проверку уже нельзя отменить.", "Откройте её состояние.")
        version = row["version"] + 1
        db.execute(
            "UPDATE kb_practice SET status='cancelled', nonce_hash=NULL, version=?, summary=?, updated_utc=? WHERE id=?",
            (version, "Проверка отменена до запуска.", now(), row["id"]),
        )
        touch_task(db, row["task_id"], "cancelled", "Проверка отменена до запуска.", "")
        return ok_body("Проверка отменена. Ничего не запускалось.", _view(db, public_id), entity_id=public_id, version=version, status="cancelled")

    return mutate(db, "practice.cancel:" + public_id, key, payload, work)


def read_practice(db, public_id: str) -> dict:
    row = _practice(db, public_id)
    data = _view(db, public_id)
    if row["result_json"]:
        data["result"] = json.loads(row["result_json"])
    return data


def parse_table(text: str) -> list[dict]:
    cards = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 5 or _separator(cells) or cells[0].lower() == "карточка":
            continue
        theses, count = _thesis_cell(cells[3])
        cards.append(
            {
                "id": cells[0],
                "title": _blank(cells[1]),
                "source": _blank(cells[2]),
                "theses": theses,
                "thesis_count": count,
                "type": cells[4],
            }
        )
    return cards


def _spec(row) -> dict | None:
    return compile_method(
        json.loads(row["steps_json"]),
        json.loads(row["criteria_json"]),
        json.loads(row["conditions_json"]),
        json.loads(row["limitations_json"]),
    )


def _competency_by_pk(db, competency_id: int):
    row = db.execute("SELECT * FROM kb_competencies WHERE id=?", (competency_id,)).fetchone()
    if not row:
        raise KbError(404, "NOT_FOUND", "Такого навыка нет.")
    return row


def _comparison(tasks: list[dict], baseline: list[dict], skilled: list[dict]) -> dict:
    def statuses(items: list[dict]) -> list[str]:
        return [str(item.get("status") or "") for item in items]

    base = statuses(baseline)
    skill = statuses(skilled)
    return {
        "task_ids": [item.get("id") for item in tasks],
        "baseline": base,
        "skill": skill,
        "skill_used": skill != base and any(item == "годится" for item in skill),
        "model_called": False,
        "verdict": "local_only",
        "note": "Три новые задания не из публичной таблицы. Независимой модели нет, «Освоено» не ставлю.",
    }


def _blocked(db, row, context_id) -> dict:
    public_id = str(uuid.uuid4())
    summary = "Для этого метода нет проверки без модели. Изученное сохранено, платный запуск не делаю."
    task_id = add_task(db, "practice", summary, "blocked", row["title"])
    stamp = now()
    db.execute(
        """
        INSERT INTO kb_practice(
          public_id, competency_id, status, exercise, cards_json, version, task_id, context_id,
          summary, created_utc, updated_utc
        ) VALUES (?, ?, 'blocked', ?, '[]', 1, ?, ?, ?, ?, ?)
        """,
        (public_id, row["id"], summary, task_id, _context(context_id), summary, stamp, stamp),
    )
    mark_status(db, row["id"], "blocked", summary + " Шаги из материала на месте.")
    return ok_body(summary, _view(db, public_id), entity_id=public_id, task_id=task_id, version=1, status="blocked")


def _cards(db, row, given) -> list[dict]:
    if given is None:
        body = db.execute("SELECT body FROM documents WHERE id=?", (row["document_id"],)).fetchone()
        return parse_table(body["body"] if body else "")
    if not isinstance(given, list) or len(given) > 30:
        raise KbError(400, "VALIDATION_REQUIRED", "Карточки нужно передать списком, не больше тридцати.")
    cards = []
    for item in given:
        if not isinstance(item, dict):
            raise KbError(400, "VALIDATION_REQUIRED", "Карточка должна быть записью, не командой.")
        extra = set(item) & _FORBIDDEN
        if extra:
            raise KbError(400, "SOURCE_FORBIDDEN", "В карточке есть команда. Я её не выполняю.", "Оставьте только поля карточки.")
        theses = item.get("theses")
        if theses is None and item.get("thesis") is not None:
            theses, count = _thesis_cell(str(item.get("thesis")))
        elif theses is None:
            theses, count = [], 0
        else:
            if not isinstance(theses, list):
                raise KbError(400, "VALIDATION_REQUIRED", "Тезисы нужно передать списком.")
            count = len([piece for piece in theses if _clean(piece).lower() not in _DASH])
        cards.append(
            {
                "id": str(item.get("id") or "")[:40],
                "title": _clean(item.get("title")),
                "source": _clean(item.get("source")),
                "theses": [_clean(piece) for piece in theses],
                "thesis_count": count,
                "type": _clean(item.get("type") or item.get("тип")),
                "date": _clean(item.get("date")),
                "signature": _clean(item.get("signature")),
                "name": _clean(item.get("name")),
                "number": _clean(item.get("number")),
            }
        )
    return cards


def _correction(value):
    if value in (None, ""):
        return None
    if not isinstance(value, dict):
        raise KbError(400, "VALIDATION_REQUIRED", "Исправление записано непонятно.")
    if set(value) & ({"source", "источник"} | _FORBIDDEN):
        raise KbError(400, "SOURCE_FORBIDDEN", "Источник не заполняется по догадке.", "Исправьте заголовок или тезис, источник не дописывайте.")
    only(value, {"id", "title", "theses"})
    theses = value.get("theses")
    if not isinstance(theses, list) or not theses:
        raise KbError(400, "VALIDATION_REQUIRED", "Для повтора нужен один тезис.")
    return {"id": str(value.get("id") or ""), "title": _clean(value.get("title")), "theses": [_clean(item) for item in theses]}


def _apply(cards: list[dict], correction: dict) -> list[dict]:
    found = False
    changed = []
    for card in cards:
        if card.get("id") == correction["id"]:
            found = True
            card = {
                **card,
                "title": correction["title"],
                "theses": correction["theses"],
                "thesis_count": len([item for item in correction["theses"] if _clean(item).lower() not in _DASH]),
            }
        changed.append(card)
    if not found:
        raise KbError(400, "VALIDATION_REQUIRED", "Такой карточки в проверке нет.")
    return changed


def _exercise(title: str, corrected: bool) -> str:
    text = (
        f"Проверить «{title}» тем же порядком, что в материале: сначала заголовок, затем источник, затем один основной тезис. "
        "Если чего-то нет — вернуть на уточнение и не заполнять источник по догадке. "
        "Результат останется на этом компьютере и никуда не отправится."
    )
    if corrected:
        text += " После этого повторить все проверки для исправленной карточки."
    return text


def _summary(runs: list[dict]) -> str:
    last = runs[-1]["cards"]
    ready = sum(1 for card in last if card["status"] == "годится")
    back = len(last) - ready
    return f"Проверено карточек: {len(last)}. Годятся: {ready}. На уточнение: {back}. Никуда не отправлено."


def _write_result(public_id: str, result: dict) -> None:
    root = (data_dir() / "practice" / public_id).resolve()
    base = (data_dir() / "practice").resolve()
    root.relative_to(base)
    root.mkdir(parents=True, exist_ok=True)
    target = root / "result.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    target.resolve().relative_to(root)


def _view(db, public_id: str) -> dict:
    row = _practice(db, public_id)
    competency = db.execute("SELECT public_id, title, status FROM kb_competencies WHERE id=?", (row["competency_id"],)).fetchone()
    return {
        "id": row["public_id"],
        "competency_id": competency["public_id"] if competency else None,
        "title": competency["title"] if competency else "",
        "status": row["status"],
        "exercise": row["exercise"],
        "summary": row["summary"],
        "version": row["version"],
        "context_id": row["context_id"],
        "published": False,
        "task_id": row["task_id"],
    }


def _practice(db, public_id: str):
    row = db.execute("SELECT * FROM kb_practice WHERE public_id=?", (public_id,)).fetchone()
    if not row:
        raise KbError(404, "NOT_FOUND", "Такой проверки нет.")
    return row


def _competency(db, public_id: str):
    row = db.execute("SELECT * FROM kb_competencies WHERE public_id=?", (public_id,)).fetchone()
    if not row:
        raise KbError(404, "NOT_FOUND", "Такого навыка нет.")
    return row


def _budget(value) -> None:
    if value not in (None, "", "0", "local"):
        raise KbError(429, "BUDGET_REQUIRED", "Платный запуск не разрешён. Локальная проверка возможна без бюджета.", "Оставьте проверку на этом компьютере.")


def _context(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) > 128:
        raise KbError(400, "VALIDATION_REQUIRED", "Контекст указан непонятно.")
    return value


def _thesis_cell(value: str) -> tuple[list[str], int]:
    word = value.strip().lower()
    if word == "один":
        return ["один"], 1
    if word == "два":
        return [], 2
    if word in _DASH:
        return [], 0
    return [value.strip()], 1


def _separator(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def _blank(value: str) -> str:
    clean = value.strip()
    return "" if clean.lower() in _DASH else clean


def _clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()
