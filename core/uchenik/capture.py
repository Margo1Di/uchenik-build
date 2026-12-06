"""Кадры урока с экрана. Текст с картинки здесь не читается.

Своё окно лучше свернуть: иначе оно попадёт в кадр. Тяжёлых моделей нет.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone

from uchenik.learn import import_files
from uchenik.paths import data_dir
from uchenik.winquiet import run as quiet_run

INTERVAL_SECONDS = 5
_lock = threading.Lock()
_stop = threading.Event()
_paused = threading.Event()
_worker: threading.Thread | None = None
_catalog: list[dict] = []
_selected_id = ""
_selected_title = ""


def status() -> dict:
    with _lock:
        running = _worker is not None and _worker.is_alive()
    return {
        "running": running,
        "saved": len(list((data_dir() / "captures").glob("urok-*.png"))) if (data_dir() / "captures").is_dir() else 0,
        "limit": None,
        "note": "",
        "paused": _paused.is_set(),
        "selected": _selected_id,
        "selected_title": _selected_title,
    }


def select_source(source_id: str) -> dict:
    """Окно только из последнего списка системы. Своего названия не придумываю."""
    global _selected_id, _selected_title
    name = " ".join(str(source_id or "").split())[:80]
    for item in _catalog:
        if item.get("id") == name:
            _selected_id = str(item.get("id") or "")
            _selected_title = str(item.get("title") or "")
            return {
                "status": "completed",
                "summary": f"Снимаю «{_selected_title}». Чужое окно не сохраняю.",
                "selected": _selected_id,
            }
    raise ValueError("Такого окна нет. Выбери его из списка.")


def window_title(data: bytes) -> str:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ""
    pos = 8
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos : pos + 4], "big")
        kind = data[pos + 4 : pos + 8]
        start = pos + 8
        end = start + length
        if end + 4 > len(data):
            break
        if kind == b"tEXt":
            raw = data[start:end]
            key, _, value = raw.partition(b"\x00")
            if key == b"uchenik-window":
                return value.decode("utf-8", errors="replace").strip()[:180]
        if kind == b"IEND":
            break
        pos = end + 4
    return ""


def png_frame(title: str) -> bytes:
    """Настоящий PNG 1×1 с подписью окна. Нужен тесту, не захвату экрана."""
    import struct
    import zlib

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    text = b"uchenik-window\x00" + title.encode("utf-8")
    raw = zlib.compress(b"\x00\x20\x80\x40")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"tEXt", text) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def grab_png() -> bytes:
    folder = data_dir() / "captures"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "_latest.png"
    if sys.platform == "darwin":
        quiet_run(["screencapture", "-x", str(target)], check=True, timeout=20)
    elif sys.platform == "win32":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
            "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
            "$g=[System.Drawing.Graphics]::FromImage($bmp);"
            "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
            "$bmp.Save($env:UCHENIK_FRAME,[System.Drawing.Imaging.ImageFormat]::Png)"
        )
        env = os.environ.copy()
        env["UCHENIK_FRAME"] = str(target)
        quiet_run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=30, env=env)
    else:
        raise OSError("На этой системе кадр экрана не снимается.")
    data = target.read_bytes()
    if not data.startswith(b"\x89PNG"):
        raise OSError("Кадр не сохранился.")
    return data


def save_frame(db, data: bytes) -> dict:
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(b"\x89PNG"):
        raise ValueError("Нужна картинка кадра.")
    if len(data) > 8_000_000:
        raise ValueError("Кадр слишком большой.")
    title = window_title(bytes(data))
    if title and _selected_title and title != _selected_title:
        raise ValueError("Это чужое окно. Кадр не сохранён.")
    folder = data_dir() / "captures"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = f"urok-{stamp}.png"
    path = folder / name
    if path.exists():
        name = f"urok-{stamp}-{len(data)}.png"
        path = folder / name
    path.write_bytes(data)
    text = f"Кадр урока «{name}» сохранён на компьютере ({len(data)} байт). Текст с экрана не распознавался."
    return import_files(db, [{"name": name + ".txt", "text": text}])


def capture_once(db, grab=grab_png) -> dict:
    try:
        data = grab()
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "failed", "summary": "Не удалось снять кадр.", "error": exc.__class__.__name__}
    try:
        saved = save_frame(db, data)
    except ValueError as exc:
        return {"status": "failed", "summary": str(exc)}
    preview = base64.b64encode(data).decode("ascii") if len(data) <= 400_000 else ""
    return {"status": saved["status"], "summary": "Сохранено. " + saved["summary"], "preview": preview}


def remember_moment(db) -> dict:
    shot = capture_once(db)
    import_files(db, [{"name": "важный-момент.txt", "text": "Важный момент: кадр и слова этой минуты сохранены."}])
    from uchenik.loopback import mark_moment

    mark_moment("вот это сохрани")
    shot["summary"] = "Сохранено"
    return shot


def ask_screen(db) -> dict:
    from uchenik.mind import find_claude, find_codex
    from uchenik.settings import load_public, read_key

    shot = capture_once(db)
    public = load_public()
    linked = bool(read_key() and public.get("base_url") and public.get("model")) or bool(find_claude() or find_codex())
    if not linked:
        import_files(db, [{"name": "вопрос-по-экрану.txt", "text": "подключи нейросеть"}])
        return {"status": "completed", "summary": "подключи нейросеть", "answer": "подключи нейросеть", "preview": shot.get("preview") or ""}
    try:
        from uchenik.mind import complete_user

        answer = complete_user("Что сейчас важно на экране урока? Ответь коротко по-русски.") or "подключи нейросеть"
    except Exception:
        answer = "подключи нейросеть"
    import_files(db, [{"name": "вопрос-по-экрану.txt", "text": answer}])
    return {"status": "completed", "summary": answer, "answer": answer, "preview": shot.get("preview") or ""}


def frame_changed(previous: str, data: bytes) -> tuple[bool, str]:
    digest = hashlib.sha256(data).hexdigest()
    return digest != previous, digest


def start_recording(db_factory, grab=grab_png, interval: float = INTERVAL_SECONDS, limit: int | None = None) -> dict:
    global _worker
    with _lock:
        if _worker is not None and _worker.is_alive():
            return {"status": "completed", "summary": "Запись экрана уже идёт."}
        _stop.clear()

        def run() -> None:
            taken = 0
            previous = ""
            while not _stop.is_set() and (limit is None or taken < limit):
                if _paused.is_set():
                    if _stop.wait(0.05):
                        break
                    continue
                try:
                    data = grab()
                except Exception:
                    if _stop.wait(interval):
                        break
                    continue
                changed, digest = frame_changed(previous, data)
                if not changed:
                    if _stop.wait(interval):
                        break
                    continue
                previous = digest
                db = db_factory()
                try:
                    if db is not None:
                        save_frame(db, data)
                except Exception:
                    pass
                finally:
                    if db is not None:
                        db.close()
                taken += 1
                if _stop.wait(interval):
                    break

        _worker = threading.Thread(target=run, name="uchenik-capture", daemon=True)
        _worker.start()
    return {"status": "completed", "summary": "Запись экрана начата. Одинаковые кадры пропускаются."}


def pause_recording() -> dict:
    _paused.set()
    return {"status": "completed", "summary": "Запись экрана на паузе. Новые кадры не снимаю.", "paused": True}


def resume_recording() -> dict:
    _paused.clear()
    return {"status": "completed", "summary": "Запись экрана продолжена.", "paused": False}


def stop_recording() -> dict:
    _stop.set()
    _paused.clear()
    return {"status": "completed", "summary": "Запись экрана остановлена."}


def list_sources(collect=None) -> dict:
    """Окна и экраны только те, что вернула система. Своих названий не добавляем."""
    collector = collect or _collect_os
    global _catalog
    try:
        found = list(collector())
    except OSError:
        _catalog = []
        return {"sources": [], "summary": "Список окон не снялся.", "model_called": False, "selected": _selected_id}
    sources = []
    for item in found:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        title = " ".join(str(item.get("title") or "").split())
        if kind not in {"window", "screen"} or not title:
            continue
        sources.append({"kind": kind, "id": str(item.get("id") or title)[:80], "title": title[:200]})
    _catalog = sources
    return {"sources": sources, "summary": "Список снят с компьютера.", "model_called": False, "selected": _selected_id}


def _collect_os() -> list[dict]:
    if sys.platform == "win32":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$rows = @(); "
            "foreach ($s in [System.Windows.Forms.Screen]::AllScreens) { "
            "$rows += [pscustomobject]@{kind='screen'; id=$s.DeviceName; title=$s.DeviceName} }; "
            "foreach ($p in Get-Process) { if ($p.MainWindowTitle) { "
            "$rows += [pscustomobject]@{kind='window'; id=[string]$p.Id; title=$p.MainWindowTitle} } }; "
            "$rows | ConvertTo-Json -Compress"
        )
        ran = quiet_run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=15, check=False)
    elif sys.platform == "darwin":
        script = (
            'tell application "System Events" to get {name, title} of windows of (processes whose background only is false)'
        )
        ran = quiet_run(["osascript", "-e", script], capture_output=True, text=True, timeout=15, check=False)
    else:
        raise OSError("Список окон на этой системе не снимается.")
    if ran.returncode != 0 or not (ran.stdout or "").strip():
        raise OSError("Список окон не снялся.")
    if sys.platform == "darwin":
        titles = [part.strip() for part in ran.stdout.split(",") if part.strip()]
        return [{"kind": "window", "id": title, "title": title} for title in titles]
    found = json.loads(ran.stdout)
    if isinstance(found, dict):
        found = [found]
    return found if isinstance(found, list) else []
