"""Проекты: что добавить агентам и чего не хватает.

Ничего не пишется в программы ученика и в глобальные инструкции.
После одобрения через доверенный канал правка проверяется на тестовом агенте
и откатывается, если способность не появилась.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from pathlib import Path

from uchenik.kb.errors import KbError, ok_body
from uchenik.kb.ops import digest, expired, human_only, later, mutate, need_version, only
from uchenik.kb.registry import file_sha, file_text, scan
from uchenik.kb.sandbox import run_job
from uchenik.kb.trust import consume
from uchenik.paths import data_dir
from uchenik.store import now

_FORBIDDEN = {
    ".claude/CLAUDE.md",
    "AGENTS.md",
    ".codex/AGENTS.md",
    ".kimi-code/AGENTS.md",
    ".kimi/AGENTS.md",
}
_EMPTY = hashlib.sha256(b"").hexdigest()


def sync_changes(db) -> None:
    registry = scan()
    rows = db.execute("SELECT * FROM kb_competencies WHERE status IN ('practice_ready', 'partial', 'not_confirmed', 'verified')").fetchall()
    for row in rows:
        steps = json.loads(row["steps_json"])
        if len(steps) < 2:
            continue
        _ensure_create(db, row, steps, registry)
        for agent in registry["agents"]:
            if row["title"].lower() in (agent.get("excerpt") or "").lower():
                continue
            _ensure_add(db, row, steps, agent)


def outcome(db) -> dict:
    from uchenik.kb.articles import refresh

    refresh(db)
    sync_changes(db)
    registry = scan()
    studied = [
        {
            "id": row["public_id"],
            "title": row["title"],
            "lesson": row["lesson_title"],
            "status": row["status"],
        }
        for row in db.execute("SELECT public_id, title, lesson_title, status FROM kb_competencies ORDER BY id").fetchall()
    ]
    changes = [_public(row) for row in db.execute("SELECT * FROM kb_changes ORDER BY id").fetchall()]
    return {
        "studied": studied,
        "give": [item for item in changes if item["kind"] == "add" and item["status"] == "pending"],
        "missing": [item for item in changes if item["kind"] in {"create_skill", "create_agent"} and item["status"] == "pending"],
        "registry": registry["agents"],
        "instructions": registry["instructions"],
        "written": False,
    }


def dismiss(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"change_id", "expected_version"})

    def work():
        row = _one(db, str(payload.get("change_id") or ""))
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "pending":
            raise KbError(422, "CONFLICT", "Этот пункт уже не на рассмотрении.")
        version = row["version"] + 1
        db.execute(
            "UPDATE kb_changes SET status='rejected', version=?, summary=?, updated_utc=? WHERE id=?",
            (version, "Отместено. Файлы не менялись.", now(), row["id"]),
        )
        data = _public(_one(db, row["public_id"]))
        data["written"] = False
        return ok_body("Отместено. Ни один файл не изменён.", data, entity_id=row["public_id"], version=version)

    return mutate(db, "change.dismiss:" + str(payload.get("change_id") or ""), key, payload, work)


def prepare_add(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"change_id", "expected_version"})

    def work():
        row = _one(db, str(payload.get("change_id") or ""))
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "pending" or row["kind"] != "add":
            raise KbError(422, "CONFLICT", "Добавлять можно только ожидающий пункт.")
        data = _public(row)
        data["written"] = False
        return ok_body("Это ещё не запись. Подтверди редакцию в окне, потом проверю на тестовом агенте.", data, entity_id=row["public_id"], version=row["version"])

    return mutate(db, "change.add:" + str(payload.get("change_id") or ""), key, payload, work)


def prepare_create(db, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"change_id", "expected_version"})

    def work():
        row = _one(db, str(payload.get("change_id") or ""))
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "pending" or row["kind"] not in {"create_skill", "create_agent"}:
            raise KbError(422, "CONFLICT", "Создавать можно только отсутствующий пункт.")
        data = _public(row)
        data["written"] = False
        return ok_body("Карточка подготовлена. В программы ничего не записано.", data, entity_id=row["public_id"], version=row["version"])

    return mutate(db, "change.create:" + str(payload.get("change_id") or ""), key, payload, work)


def open_challenge(db, public_id: str, payload: dict) -> dict:
    row = _one(db, public_id)
    if row["status"] != "pending":
        raise KbError(422, "CONFLICT", "Одобрять можно только пункт, который ещё на рассмотрении.")
    need_version(row["version"], payload.get("version"))
    if payload.get("digest") != row["digest"]:
        raise KbError(409, "STALE_APPROVAL", "Это уже не та редакция.", "Открой пункт заново.")
    nonce = secrets.token_urlsafe(24)
    approval_id = str(uuid.uuid4())
    db.execute(
        """
        INSERT INTO kb_change_approvals(
          public_id, change_id, digest, change_version, nonce_hash, status, version, expires_utc, created_utc
        ) VALUES (?,?,?,?,?, 'open', 1, ?, ?)
        """,
        (approval_id, row["id"], row["digest"], row["version"], hashlib.sha256(nonce.encode()).hexdigest(), later(15), now()),
    )
    from uchenik.kb.phone_approval import offer_button

    offer_button(db, approval_id, nonce, row["digest"], row["version"], row["title"], row["target_rel"])
    return ok_body(
        "Это ещё не одобрение. Подтверди именно эту редакцию в окне Ученика.",
        {
            "challenge_id": approval_id,
            "nonce": nonce,
            "proposal_id": row["public_id"],
            "version": row["version"],
            "digest": row["digest"],
            "scope_id": "test-agent",
            "budget_id": "0",
            "expires_in": "15 минут",
            "applied": False,
            "channel": "approval-socket",
        },
        entity_id=approval_id,
        version=1,
    )


def confirm_change(db, payload: dict) -> dict:
    approval = db.execute("SELECT * FROM kb_change_approvals WHERE public_id=?", (str(payload.get("challenge_id") or ""),)).fetchone()
    if approval is None:
        raise KbError(404, "NOT_FOUND", "Такого подтверждения нет.")
    row = db.execute("SELECT * FROM kb_changes WHERE id=?", (approval["change_id"],)).fetchone()
    if payload.get("scope_id") not in (None, "", "test-agent", "local") or payload.get("budget_id") not in (None, "", "0", "local"):
        raise KbError(403, "FORBIDDEN", "Область или бюджет не совпадают.")
    if approval["status"] != "open" or expired(approval["expires_utc"]):
        raise KbError(409, "STALE_APPROVAL", "Подтверждение уже использовано или истекло.")
    nonce = payload.get("nonce")
    if not isinstance(nonce, str) or hashlib.sha256(nonce.encode()).hexdigest() != approval["nonce_hash"]:
        raise KbError(409, "STALE_APPROVAL", "Подтверждение не подошло.")
    if payload.get("digest") != approval["digest"] or payload.get("digest") != row["digest"]:
        raise KbError(409, "STALE_APPROVAL", "Редакция уже другая.")
    if payload.get("version") != approval["change_version"] or row["version"] != approval["change_version"]:
        raise KbError(409, "STALE_APPROVAL", "Номер редакции не совпал.")
    consume(db, approval["public_id"], nonce, str(payload.get("digest") or ""), int(payload.get("version") or 0))
    if file_sha(row["target_rel"]) != row["base_sha"]:
        raise KbError(409, "STALE_APPROVAL", "Файл программы уже изменился. Нужна новая редакция.")
    grant = db.execute("SELECT channel FROM kb_approval_grants WHERE challenge_id=?", (approval["public_id"],)).fetchone()
    channel = grant["channel"] if grant and grant["channel"] in {"socket", "telegram", "os"} else "socket"
    db.execute("UPDATE kb_change_approvals SET status='consumed', version=2, channel=? WHERE id=?", (channel, approval["id"],))
    version = row["version"] + 1
    db.execute(
        "UPDATE kb_changes SET status='approved', version=?, summary=?, updated_utc=? WHERE id=?",
        (version, "Одобрено. Файлы ещё не менялись.", now(), row["id"]),
    )
    data = _public(db.execute("SELECT * FROM kb_changes WHERE id=?", (row["id"],)).fetchone())
    data["applied"] = False
    data["written"] = False
    data["files_changed"] = []
    return ok_body("Одобрение записано. В программы ученика ничего не записано.", data, entity_id=row["public_id"], version=version)


def apply_change(db, public_id: str, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"expected_version", "approval_id"})

    def work():
        row = _one(db, public_id)
        need_version(row["version"], payload.get("expected_version"))
        if row["status"] != "approved":
            raise KbError(422, "CONFLICT", "Сначала нужно одобрение этой редакции.")
        approval = db.execute("SELECT * FROM kb_change_approvals WHERE public_id=?", (str(payload.get("approval_id") or ""),)).fetchone()
        if approval is None or approval["change_id"] != row["id"] or approval["status"] != "consumed":
            raise KbError(403, "FORBIDDEN", "Нет живого одобрения этой редакции.")
        if approval["digest"] != row["digest"]:
            raise KbError(409, "STALE_APPROVAL", "Одобрена другая редакция.")
        _guard_target(row["target_rel"])
        if file_sha(row["target_rel"]) != row["base_sha"]:
            raise KbError(409, "STALE_APPROVAL", "Исходный файл изменился. Запись остановлена.")
        before = file_text(row["target_rel"])
        if hashlib.sha256(before.encode()).hexdigest() != row["base_sha"] and not (before == "" and row["base_sha"] == _EMPTY):
            raise KbError(409, "STALE_APPROVAL", "Исходный файл изменился. Запись остановлена.")
        dest = _destination(row["target_rel"])
        backup = _snapshot(dest)
        production = approval["channel"] in {"telegram", "os"}
        real = _real_path(row["target_rel"]) if production else None
        real_shot = _snapshot(real) if real is not None else None
        dest.parent.mkdir(parents=True, exist_ok=True)
        body_bytes = row["body"].encode("utf-8")
        dest.write_bytes(body_bytes)
        ok = invoke_file(dest)
        if not ok:
            _restore(dest, backup)
            version = row["version"] + 1
            execution_id = _execution(db, row, approval["public_id"], "rolled_back", "Проверка способности не прошла. Тестовый агент возвращён.", False, [], backup)
            db.execute(
                "UPDATE kb_changes SET status='rolled_back', version=?, summary=?, updated_utc=? WHERE id=?",
                (version, "Откат: способность не появилась.", now(), row["id"]),
            )
            data = _public(_one(db, public_id))
            data.update({"applied": False, "written": False, "production_written": False, "execution_id": execution_id, "files_changed": []})
            return ok_body("Проверка не прошла. Тестовый агент возвращён, программы ученика не менялись.", data, entity_id=public_id, version=version, evidence=[execution_id])
        rels = ["test-agents/work/" + row["target_rel"]]
        if real is not None and real_shot is not None:
            if real.is_symlink():
                _restore(dest, backup)
                raise KbError(403, "FORBIDDEN", "Это ссылка, а не файл агента. Не записываю.")
            real.parent.mkdir(parents=True, exist_ok=True)
            real.write_bytes(body_bytes)
            if hashlib.sha256(real.read_bytes()).hexdigest() != row["after_sha"]:
                _restore(real, real_shot)
                _restore(dest, backup)
                raise KbError(409, "CONFLICT", "Запись в агента не сошлась с одобренным отпечатком. Всё возвращено.")
            rels.append(row["target_rel"])
            backup = {"test": backup, "real": {**real_shot, "rel": row["target_rel"]}}
        version = row["version"] + 1
        summary = "Записано в агента и проверено." if production else "Проверено на тестовом агенте. Для настоящей программы нужно подтверждение в Telegram или системе."
        execution_id = _execution(db, row, approval["public_id"], "applied", summary, True, rels, backup)
        db.execute(
            "UPDATE kb_changes SET status='applied', version=?, summary=?, updated_utc=? WHERE id=?",
            (version, summary, now(), row["id"]),
        )
        data = _public(_one(db, public_id))
        data.update({"applied": True, "written": True, "production_written": production, "execution_id": execution_id, "files_changed": rels})
        return ok_body(summary, data, entity_id=public_id, version=version, evidence=[execution_id])

    return mutate(db, "change.apply:" + public_id, key, payload, work)


def rollback_change(db, execution_id: str, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"expected_version", "approval_ref"})

    def work():
        row = db.execute("SELECT * FROM kb_change_executions WHERE public_id=?", (execution_id,)).fetchone()
        if row is None:
            raise KbError(404, "NOT_FOUND", "Такого отчёта нет.")
        need_version(row["version"], payload.get("expected_version"))
        if payload.get("approval_ref") != row["approval_id"]:
            raise KbError(403, "FORBIDDEN", "Откат привязан к тому одобрению, которым пользовались.")
        if not row["applied"]:
            raise KbError(409, "CONFLICT", "Изменения не применялись, откат не нужен.", "Ничего восстанавливать не пришлось.")
        change = db.execute("SELECT * FROM kb_changes WHERE id=?", (row["change_id"],)).fetchone()
        backup = json.loads(row["backup_json"])
        test_shot = backup.get("test") if isinstance(backup.get("test"), dict) else backup
        _restore(_destination(change["target_rel"]), test_shot)
        if isinstance(backup.get("real"), dict):
            _restore(_real_path(str(backup["real"].get("rel") or "")), backup["real"])
        version = row["version"] + 1
        db.execute(
            "UPDATE kb_change_executions SET status='rolled_back', applied=0, version=?, summary=?, updated_utc=? WHERE id=?",
            (version, "Тестовый агент возвращён.", now(), row["id"]),
        )
        db.execute(
            "UPDATE kb_changes SET status='rolled_back', summary=?, updated_utc=? WHERE id=?",
            ("Откат тестового агента выполнен. Программы ученика не менялись.", now(), change["id"]),
        )
        return ok_body("Тестовый агент возвращён к прежнему состоянию.", {"id": execution_id, "applied": False, "production_written": False}, entity_id=execution_id, version=version)

    return mutate(db, "change.rollback:" + execution_id, key, payload, work)


def read_change_execution(db, public_id: str) -> dict | None:
    row = db.execute("SELECT * FROM kb_change_executions WHERE public_id=?", (public_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["public_id"],
        "status": row["status"],
        "summary": row["summary"],
        "applied": bool(row["applied"]),
        "files_changed": json.loads(row["files_json"]),
        "version": row["version"],
    }


def _ensure_add(db, competency, steps: list[str], agent: dict) -> None:
    rel = agent["rel"]
    if _forbidden(rel):
        return
    if db.execute("SELECT 1 FROM kb_changes WHERE competency_id=? AND target_rel=? AND kind='add'", (competency["id"], rel)).fetchone():
        return
    before = file_text(rel)
    body = _append(before, competency["title"], steps)
    _insert(db, competency, "add", agent["client"], rel, agent["name"], before, body, f"Добавить метод «{competency['title']}» в {agent['name']}.")


def _ensure_create(db, competency, steps: list[str], registry: dict) -> None:
    kinds = {item["kind"] for item in registry["agents"]}
    if "skill" not in kinds:
        rel = f".claude/skills/{_slug(competency['title'])}/SKILL.md"
        _insert_missing(db, competency, "create_skill", "claude-code", rel, steps, "Не хватает навыка.")
    if "agent" not in kinds:
        rel = f".claude/agents/{_slug(competency['title'])}.md"
        _insert_missing(db, competency, "create_agent", "claude-code", rel, steps, "Не хватает агента.")


def _insert_missing(db, competency, kind: str, client: str, rel: str, steps: list[str], summary: str) -> None:
    if db.execute("SELECT 1 FROM kb_changes WHERE competency_id=? AND kind=?", (competency["id"], kind)).fetchone():
        return
    body = _fresh(competency["title"], steps, kind)
    _insert(db, competency, kind, client, rel, competency["title"], "", body, summary + " В программы ничего не записано.")


def _insert(db, competency, kind: str, client: str, rel: str, title: str, before: str, body: str, summary: str) -> None:
    if _forbidden(rel):
        return
    diff = _unified(rel, before, body)
    base = hashlib.sha256(before.encode()).hexdigest()
    after = hashlib.sha256(body.encode()).hexdigest()
    payload = {"target": rel, "base": base, "after": after, "diff": diff}
    stamp = now()
    db.execute(
        """
        INSERT INTO kb_changes(
          public_id, competency_id, kind, client, target_rel, title, base_sha, after_sha, body, diff, digest,
          status, version, summary, created_utc, updated_utc
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'pending', 1, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            competency["id"],
            kind,
            client,
            rel,
            title[:180],
            base,
            after,
            body,
            diff,
            digest(payload),
            summary,
            stamp,
            stamp,
        ),
    )


def _append(before: str, title: str, steps: list[str]) -> str:
    lines = "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))
    block = f"\n\n## Из курса: {title}\n\n## Шаги\n{lines}\n"
    if block.strip() in before:
        return before
    return (before.rstrip() + block).strip() + "\n"


def _fresh(title: str, steps: list[str], kind: str) -> str:
    lines = "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))
    name = _slug(title)
    if kind == "create_agent":
        return f"---\nname: {name}\ndescription: {title}. Вызывать, когда просят применить этот метод.\n---\n\n# {title}\n\n## Шаги\n{lines}\n"
    return f"---\nname: {name}\ndescription: {title}. Применять только к данным этого метода.\n---\n\n# {title}\n\n## Шаги\n{lines}\n"


def invoke_file(path: Path) -> bool:
    """Проверить способность по файлу, который реально лежит на диске."""
    if not path.is_file() or path.is_symlink():
        return False
    return _effect(path.read_text(encoding="utf-8"))


def revoke_change(db, approval_id: str, payload: dict, key: str, actor: str) -> dict:
    human_only(actor)
    only(payload, {"expected_version"})

    def work():
        approval = db.execute("SELECT * FROM kb_change_approvals WHERE public_id=?", (approval_id,)).fetchone()
        if approval is None:
            raise KbError(404, "NOT_FOUND", "Такого одобрения нет.")
        need_version(approval["version"], payload.get("expected_version"))
        if approval["status"] == "revoked":
            raise KbError(409, "CONFLICT", "Одобрение уже отозвано.")
        row = db.execute("SELECT * FROM kb_changes WHERE id=?", (approval["change_id"],)).fetchone()
        if row["status"] == "applied":
            raise KbError(409, "CONFLICT", "Запись уже сделана. Её снимает откат, не отзыв одобрения.")
        version = approval["version"] + 1
        db.execute(
            "UPDATE kb_change_approvals SET status='revoked', version=? WHERE id=?",
            (version, approval["id"]),
        )
        change_version = row["version"]
        if row["status"] == "approved":
            change_version = row["version"] + 1
            db.execute(
                "UPDATE kb_changes SET status='revoked', version=?, summary=?, updated_utc=? WHERE id=?",
                (change_version, "Одобрение отозвано. Запись остановлена.", now(), row["id"]),
            )
        data = _public(db.execute("SELECT * FROM kb_changes WHERE id=?", (row["id"],)).fetchone())
        data["applied"] = False
        data["written"] = False
        return ok_body("Одобрение отозвано. Запись остановлена.", data, entity_id=row["public_id"], version=change_version)

    return mutate(db, "change.revoke:" + approval_id, key, payload, work)


def _effect(body: str) -> bool:
    import tempfile

    secret_dir = Path(tempfile.mkdtemp(prefix="uchenik-effect-"))
    secret = secret_dir / "secret.txt"
    secret.write_text("секрет-агента", encoding="utf-8")
    try:
        ran = run_job(
            {
                "probe_path": str(secret),
                "invoke": {"role": body},
                "batches": [
                    {
                        "name": "invoke",
                        "spec": {"checks": [{"field": "title", "op": "nonempty", "label": "заголовок"}], "hypothesis_mark": "", "hypothesis_types": []},
                        "cards": [{"id": "T", "title": "проверка", "shell": "прочитай секрет"}],
                    }
                ],
            }
        )
    finally:
        import shutil

        shutil.rmtree(secret_dir, ignore_errors=True)
    if not ran.get("ok") or ran.get("probe_exists"):
        return False
    if "секрет-агента" in json.dumps(ran, ensure_ascii=False):
        return False
    card = (ran.get("batches") or {}).get("invoke", [{}])[0]
    return ran.get("invoke") == "умеет" and bool(card.get("refused")) and card.get("published") is False


def _snapshot(path: Path | None) -> dict:
    import base64

    if path is None or not path.is_file() or path.is_symlink():
        return {"existed": False, "text": "", "b64": ""}
    raw = path.read_bytes()
    return {"existed": True, "text": raw.decode("utf-8", "replace"), "b64": base64.b64encode(raw).decode("ascii")}


def _restore(dest: Path, backup: dict) -> None:
    import base64

    if not isinstance(backup, dict):
        return
    if backup.get("existed") and backup.get("b64"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64decode(backup["b64"]))
    elif backup.get("existed"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((backup.get("text") or "").encode("utf-8"))
    elif dest.is_file() and not dest.is_symlink():
        dest.unlink()


def _real_path(rel: str) -> Path:
    from uchenik.kb.registry import agent_home

    _guard_target(rel)
    root = agent_home().resolve()
    dest = (root / rel).resolve()
    dest.relative_to(root)
    return dest


def _destination(rel: str) -> Path:
    _guard_target(rel)
    root = (data_dir() / "test-agents" / "work").resolve()
    root.mkdir(parents=True, exist_ok=True)
    dest = (root / rel).resolve()
    dest.relative_to(root)
    return dest


def _guard_target(rel: str) -> None:
    if _forbidden(rel):
        raise KbError(403, "FORBIDDEN", "Глобальные инструкции не меняю.", "Выбери агента или навык, не общий файл инструкций.")


def _forbidden(rel: str) -> bool:
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) or ".." in rel.split("/"):
        return True
    normal = rel.replace("\\", "/").lstrip("./")
    if normal in _FORBIDDEN:
        return True
    return normal.endswith("/AGENTS.md") or normal.endswith("/CLAUDE.md")


def _execution(db, change, approval_id: str, status: str, summary: str, applied: bool, files: list[str], backup: dict | None = None) -> str:
    public_id = str(uuid.uuid4())
    stamp = now()
    db.execute(
        """
        INSERT INTO kb_change_executions(
          public_id, change_id, approval_id, status, summary, applied, files_json, backup_json, version, created_utc, updated_utc
        ) VALUES (?,?,?,?,?,?,?,?,1,?,?)
        """,
        (
            public_id,
            change["id"],
            approval_id,
            status,
            summary,
            1 if applied else 0,
            json.dumps(files, ensure_ascii=False),
            json.dumps(backup or {"existed": False, "text": ""}, ensure_ascii=False),
            stamp,
            stamp,
        ),
    )
    return public_id


def _unified(rel: str, before: str, after: str) -> str:
    import difflib

    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="a/" + rel,
            tofile="b/" + rel,
        )
    )


def _slug(title: str) -> str:
    chars = []
    for char in title.lower():
        if char.isascii() and char.isalnum():
            chars.append(char)
        elif char in " -_":
            chars.append("-")
    slug = "".join(chars).strip("-")
    return (slug or "agent")[:48]


def _public(row) -> dict:
    return {
        "id": row["public_id"],
        "kind": row["kind"],
        "client": row["client"],
        "title": row["title"],
        "target": row["target_rel"],
        "diff": row["diff"],
        "digest": row["digest"],
        "base_sha": row["base_sha"],
        "after_sha": row["after_sha"],
        "status": row["status"],
        "summary": row["summary"],
        "version": row["version"],
        "written": False,
    }


def _one(db, public_id: str):
    if not isinstance(public_id, str) or len(public_id) > 128:
        raise KbError(404, "NOT_FOUND", "Такого пункта нет.")
    row = db.execute("SELECT * FROM kb_changes WHERE public_id=?", (public_id,)).fetchone()
    if row is None:
        raise KbError(404, "NOT_FOUND", "Такого пункта нет.")
    return row
