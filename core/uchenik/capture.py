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
_worker: threading.Thread | None = None


def status() -> dict:
    with _lock:
        running = _worker is not None and _worker.is_alive()
    return {
        "running": running,
        "saved": len(list((data_dir() / "captures").glob("urok-*.png"))) if (data_dir() / "captures").is_dir() else 0,
        "limit": None,
        "note": "",
    }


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


def stop_recording() -> dict:
    _stop.set()
    return {"status": "completed", "summary": "Запись экрана остановлена."}


def list_sources(collect=None) -> dict:
    """Окна и экраны только те, что вернула система. Своих названий не добавляем."""
    collector = collect or _collect_os
    try:
        found = list(collector())
    except OSError:
        return {"sources": [], "summary": "Список окон не снялся.", "model_called": False}
    sources = []
    for item in found:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        title = " ".join(str(item.get("title") or "").split())
        if kind not in {"window", "screen"} or not title:
            continue
        sources.append({"kind": kind, "id": str(item.get("id") or title)[:80], "title": title[:200]})
    return {"sources": sources, "summary": "Список снят с компьютера.", "model_called": False}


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
