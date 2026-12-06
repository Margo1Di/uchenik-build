"""Один процесс ядра на папку данных. Окно его не забирает с собой.

На Windows имя Job Object держит единственный экземпляр и не включает
KILL_ON_JOB_CLOSE: закрытие окна не гасит ядро и чужие процессы клиентов.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone

from uchenik.auth import runtime_dir
from uchenik.migrate import current_version
from uchenik.paths import data_dir

_LOCK = None
_JOB = None
_INSTANCE = ""
_SERVER = None


def instance_id() -> str:
    global _INSTANCE
    if not _INSTANCE:
        _INSTANCE = str(uuid.uuid4())
    return _INSTANCE


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(moment: datetime | None = None) -> str:
    return (moment or _now()).isoformat()


def _lock_file(handle) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _windows_job_is_ours() -> bool:
    """True, если это первый ядро в сессии. False, если имя уже занято."""
    global _JOB
    if sys.platform != "win32":
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.SetLastError.argtypes = [ctypes.c_ulong]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    # Имя Job Object без флага, который убивает процессы при закрытии ручки.
    kernel32.SetLastError(0)
    handle = kernel32.CreateJobObjectW(None, "Local\\UchenikKernel")
    if not handle:
        return True
    if ctypes.get_last_error() == 183:
        kernel32.CloseHandle(handle)
        return False
    _JOB = handle
    return True


def _release_job() -> None:
    global _JOB
    if not _JOB or sys.platform != "win32":
        _JOB = None
        return
    import ctypes

    ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(_JOB)
    _JOB = None


def release_instance() -> None:
    global _LOCK
    handle = _LOCK
    _LOCK = None
    if handle is not None:
        handle.close()
    _release_job()


def acquire_instance() -> str:
    """'owner' или 'already'. Владелец держит замок, пока ядро слушает."""
    global _LOCK
    if not _windows_job_is_ours():
        return "already"
    path = runtime_dir() / "instance.lock"
    handle = open(path, "a+", encoding="utf-8")
    try:
        if handle.tell() == 0:
            handle.write("1")
            handle.flush()
        _lock_file(handle)
    except (OSError, BlockingIOError):
        handle.close()
        _release_job()
        return "already"
    _LOCK = handle
    return "owner"


def publish_instance(port: int) -> None:
    import stat
    import tempfile
    from pathlib import Path

    from uchenik.auth import token_for

    payload = {
        "instance_id": instance_id(),
        "version": _version(),
        "pid": os.getpid(),
        "port": port,
        "schema": _schema_version(),
    }
    path = runtime_dir() / "instance.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    # Порт без секрета. Секрет моста — машинный, не человеческий.
    temp = Path(tempfile.gettempdir())
    (temp / "uchenik-port.txt").write_text(str(port), encoding="utf-8")
    token_path = temp / "uchenik-token.txt"
    token_path.write_text(token_for("machine"), encoding="utf-8")
    try:
        os.chmod(token_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def read_instance() -> dict:
    path = runtime_dir() / "instance.json"
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def bind_server(server) -> None:
    global _SERVER
    _SERVER = server


def request_stop() -> dict:
    server = _SERVER
    if server is not None:
        import threading
        import time

        def halt() -> None:
            time.sleep(0.05)
            server.shutdown()

        threading.Thread(target=halt, name="uchenik-stop", daemon=True).start()
    return {"schema_version": 1, "status": "stopping", "summary": "Ученик завершает работу."}


def append_event(db: sqlite3.Connection, stream: str, kind: str, body: dict, commit: bool = True) -> int:
    row = db.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 FROM schema_events WHERE stream=?",
        (stream,),
    ).fetchone()
    seq = int(row[0])
    db.execute(
        "INSERT INTO schema_events(stream, seq, kind, body, created_utc) VALUES (?,?,?,?,?)",
        (stream, seq, kind, json.dumps(body, ensure_ascii=False), _stamp()),
    )
    if commit:
        db.commit()
        from uchenik.events import wake

        wake()
    return seq


def recover_tasks(db: sqlite3.Connection) -> dict:
    """После запуска один писатель забирает оборванные задачи.

    Эффект, уже записанный в контрольной точке, второй раз не выполняется.
    Захват сам не продолжается: в журнал пишется пропуск.
    """
    finished: list[str] = []
    requeued: list[str] = []
    rows = db.execute("SELECT id, detail FROM tasks WHERE status='running' ORDER BY created_utc").fetchall()
    for row in rows:
        detail = row["detail"] or ""
        if detail.startswith("checkpoint:"):
            db.execute(
                "UPDATE tasks SET status='completed', lease_owner='', lease_until='', updated_utc=? WHERE id=?",
                (_stamp(), row["id"]),
            )
            finished.append(row["id"])
        else:
            db.execute(
                """
                UPDATE tasks
                SET status='queued', lease_owner='', lease_until='', summary=?, updated_utc=?
                WHERE id=?
                """,
                ("Ждёт продолжения после остановки.", _stamp(), row["id"]),
            )
            requeued.append(row["id"])
    append_event(db, "capture", "capture.gap", {"reason": "restart", "resumed": False})
    if finished or requeued:
        append_event(db, "tasks", "tasks.recovered", {"finished": finished, "requeued": requeued})
    return {"finished": finished, "requeued": requeued}


def claim_lease(db: sqlite3.Connection, task_id: str, owner: str, seconds: int = 30, now: datetime | None = None) -> bool:
    moment = now or _now()
    row = db.execute(
        "SELECT lease_owner, lease_until FROM tasks WHERE id=?",
        (task_id,),
    ).fetchone()
    if row is None:
        return False
    until = row["lease_until"] or ""
    holder = row["lease_owner"] or ""
    if holder and holder != owner and until > _stamp(moment):
        return False
    expiry = _stamp(moment + timedelta(seconds=seconds))
    db.execute(
        "UPDATE tasks SET lease_owner=?, lease_until=?, updated_utc=? WHERE id=?",
        (owner, expiry, _stamp(moment), task_id),
    )
    db.commit()
    return True


def _version() -> str:
    from uchenik import __version__

    return __version__


def _schema_version() -> int:
    from uchenik.store import connect

    db = connect()
    try:
        return current_version(db)
    finally:
        db.close()
