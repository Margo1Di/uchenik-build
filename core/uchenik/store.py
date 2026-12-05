from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from uchenik.paths import data_dir

_WORD = re.compile(r"[\wЁё-]{2,}", re.UNICODE)


def connect() -> sqlite3.Connection:
    path = data_dir() / "uchenik.sqlite"
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS documents (
          id INTEGER PRIMARY KEY,
          source TEXT NOT NULL,
          title TEXT NOT NULL,
          body TEXT NOT NULL,
          sha256 TEXT NOT NULL,
          created_utc TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
          title, body, source, content='documents', content_rowid='id'
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id TEXT PRIMARY KEY,
          intent TEXT NOT NULL,
          status TEXT NOT NULL,
          summary TEXT NOT NULL,
          detail TEXT NOT NULL,
          created_utc TEXT NOT NULL,
          updated_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS turns (
          id INTEGER PRIMARY KEY,
          role TEXT NOT NULL,
          body TEXT NOT NULL,
          model_called INTEGER NOT NULL,
          created_utc TEXT NOT NULL
        );
        """
    )
    from uchenik.kb.schema import ensure

    ensure(db)
    return db


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_task(db: sqlite3.Connection, intent: str, summary: str) -> str:
    task_id = str(uuid.uuid4())
    stamp = now()
    db.execute(
        "INSERT INTO tasks(id, intent, status, summary, detail, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?)",
        (task_id, intent, "running", summary, "", stamp, stamp),
    )
    db.commit()
    return task_id


def finish_task(db: sqlite3.Connection, task_id: str, status: str, summary: str, detail: str) -> None:
    db.execute(
        "UPDATE tasks SET status=?, summary=?, detail=?, updated_utc=? WHERE id=?",
        (status, summary, detail, now(), task_id),
    )
    db.commit()


def list_documents(db: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = db.execute(
        "SELECT source, title, created_utc FROM documents ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_tasks(db: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = db.execute(
        "SELECT id, intent, status, summary, detail, created_utc, updated_utc FROM tasks ORDER BY created_utc DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def add_document(db: sqlite3.Connection, source: str, title: str, body: str) -> str:
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    existing = db.execute("SELECT id FROM documents WHERE sha256=? AND source=?", (digest, source)).fetchone()
    if existing:
        return "duplicate"
    stamp = now()
    cursor = db.execute(
        "INSERT INTO documents(source, title, body, sha256, created_utc) VALUES (?,?,?,?,?)",
        (source, title, body, digest, stamp),
    )
    row_id = cursor.lastrowid
    db.execute(
        "INSERT INTO documents_fts(rowid, title, body, source) VALUES (?,?,?,?)",
        (row_id, title, body, source),
    )
    return digest


def fts_query(text: str) -> str | None:
    words = _WORD.findall(text or "")
    if not words:
        return None
    parts = []
    for word in words[:12]:
        clean = word.replace('"', "")
        if len(clean) >= 6:
            parts.append('"' + clean[:5] + '"*')
        else:
            parts.append('"' + clean + '"')
    return " OR ".join(parts)


def search(db: sqlite3.Connection, text: str, limit: int = 8) -> list[dict]:
    query = fts_query(text)
    if not query:
        return []
    try:
        rows = db.execute(
            """
            SELECT source, title,
                   snippet(documents_fts, 1, '', '', ' … ', 28) AS snippet
            FROM documents_fts
            WHERE documents_fts MATCH ?
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"source": row["source"], "title": row["title"], "snippet": row["snippet"]} for row in rows]


def add_turn(db: sqlite3.Connection, role: str, body: str, model_called: bool) -> None:
    db.execute(
        "INSERT INTO turns(role, body, model_called, created_utc) VALUES (?,?,?,?)",
        (role, body, 1 if model_called else 0, now()),
    )


def list_turns(db: sqlite3.Connection, limit: int = 40) -> list[dict]:
    rows = db.execute(
        "SELECT role, body, model_called, created_utc FROM turns ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in reversed(rows)]
