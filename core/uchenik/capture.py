"""Кадры урока с экрана. Текст с картинки здесь не читается.

Своё окно лучше свернуть: иначе оно попадёт в кадр. Тяжёлых моделей нет.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import threading
from datetime import datetime, timezone

from uchenik.learn import import_files
from uchenik.paths import data_dir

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
        subprocess.run(["screencapture", "-x", str(target)], check=True, timeout=20)
    elif sys.platform == "win32":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
            "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
            "$g=[System.Drawing.Graphics]::FromImage($bmp);"
            "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
            f"$bmp.Save('{target}',[System.Drawing.Imaging.ImageFormat]::Png)"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=30)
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
    return {"status": saved["status"], "summary": "Кадр урока сохранён. " + saved["summary"]}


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
