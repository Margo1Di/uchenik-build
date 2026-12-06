"""Системный звук вебинара. На Windows — колонки через WASAPI. На Mac — микрофон."""

from __future__ import annotations

import sys
import threading
import wave
from pathlib import Path

from uchenik.paths import data_dir

_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None
_lines: list[str] = []
_marks: list[dict] = []


def sound_status() -> dict:
    if sys.platform == "win32":
        try:
            import pyaudiowpatch  # noqa: F401
        except Exception:
            found = {
                "source": "mic",
                "label": "Звук: микрофон. Системный звук на этом компьютере не открылся.",
            }
        else:
            found = {"source": "wasapi", "label": "Звук: системный, то, что слышно из колонок"}
    else:
        found = {"source": "mic", "label": "Звук: микрофон"}
    hearing = _thread is not None and _thread.is_alive()
    try:
        from uchenik.capture import status as capture_status

        seeing = bool(capture_status().get("running"))
    except Exception:
        seeing = False
    with _lock:
        remembering = bool(_lines or _marks)
    found["hear"] = hearing
    found["see"] = seeing
    found["remember"] = remembering
    return found


def start_listen() -> dict:
    global _thread
    status = sound_status()
    if status["source"] != "wasapi":
        return status
    with _lock:
        if _thread is not None and _thread.is_alive():
            return status
        _stop.clear()
        _lines.clear()
        _marks.clear()
        _thread = threading.Thread(target=_listen, name="uchenik-loopback", daemon=True)
        _thread.start()
    return status


def append_text(text: str) -> None:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return
    with _lock:
        _lines.append(cleaned)


def append_audio(data: bytes) -> dict:
    if not data or len(data) > 2_000_000:
        return {"text": ""}
    try:
        from uchenik.voice.audio import decode_audio
        from uchenik.voice.worker import recognize_samples

        samples, rate = decode_audio(data, "speech.wav")
        text = recognize_samples(samples, rate)
    except Exception:
        return {"text": ""}
    append_text(text)
    return {"text": text}


def mark_moment(label: str = "вот это сохрани") -> dict:
    with _lock:
        tail = _lines[-1] if _lines else ""
        _marks.append({"label": label[:80], "text": tail})
    return {"marked": True}


def marks() -> list[dict]:
    with _lock:
        return list(_marks)


def pause_listen() -> dict:
    _stop.set()
    return sound_status()


def stop_listen() -> str:
    _stop.set()
    thread = _thread
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2)
    with _lock:
        return " ".join(item for item in _lines if item).strip()


def _listen() -> None:
    while not _stop.is_set():
        wav = _capture(4)
        if wav is None:
            return
        try:
            from uchenik.voice.worker import recognize_wav

            text = recognize_wav(wav).strip()
        except Exception:
            return
        finally:
            try:
                wav.unlink()
            except OSError:
                pass
        if text:
            with _lock:
                _lines.append(text)


def _capture(seconds: int) -> Path | None:
    try:
        import numpy as np
        import pyaudiowpatch as pyaudio
    except Exception:
        return None
    audio = pyaudio.PyAudio()
    try:
        wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)
        speaker = audio.get_device_info_by_index(wasapi["defaultOutputDevice"])
        loop = speaker if speaker.get("isLoopbackDevice") else None
        if loop is None:
            for item in audio.get_loopback_device_info_generator():
                if speaker["name"] in item["name"]:
                    loop = item
                    break
        if loop is None:
            return None
        rate = int(loop["defaultSampleRate"])
        channels = max(1, int(loop["maxInputChannels"]))
        block = 1024
        frames: list[bytes] = []
        chunks = max(1, int(rate / block * seconds))
        with audio.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=int(loop["index"]),
            frames_per_buffer=block,
        ) as stream:
            for _ in range(chunks):
                if _stop.is_set():
                    break
                frames.append(stream.read(block, exception_on_overflow=False))
    except Exception:
        return None
    finally:
        audio.terminate()
    if not frames:
        return None
    samples = np.frombuffer(b"".join(frames), dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != 16000 and len(samples):
        count = max(1, int(len(samples) * 16000 / rate))
        samples = np.interp(np.linspace(0, len(samples) - 1, count), np.arange(len(samples)), samples)
    samples = samples.astype(np.int16)
    folder = data_dir() / "webinar"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "loop.wav"
    with wave.open(str(target), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(samples.tobytes())
    return target
