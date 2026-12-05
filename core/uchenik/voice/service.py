"""Связка окна и голоса. Модель провайдера для распознавания не вызывается."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timezone

from uchenik.dialogue import reply
from uchenik.voice.audio import VoiceError, decode_audio, write_wav
from uchenik.voice.engine import transcribe_wav_file
from uchenik.voice.model import MODEL_HINT, download_state, model_ready
from uchenik.voice.save import correct, last_answer, latest_pending, save_this, search_saved
from uchenik.voice.session import (
    begin_listen_gate,
    begin_speech,
    clear_busy,
    context_id,
    echo_of_tts,
    end_speech,
    interrupt,
    mark_error,
    mark_idle,
    mark_initiative,
    mark_thinking,
    may_speak,
    status,
    try_busy,
    update,
)
from uchenik.voice.speak import runs_inline, start, stop
from uchenik.voice.streams import OWNER_MIC, is_user_stream
from uchenik.voice.text import is_save_command, similar
from uchenik.paths import data_dir

_TRANSCRIBER = None
_PAGE = None


def bind_transcriber(fn) -> None:
    global _TRANSCRIBER
    _TRANSCRIBER = fn


def bind_page_reader(fn) -> None:
    global _PAGE
    _PAGE = fn


def voice_status() -> dict:
    found = status()
    found["model_ready"] = model_ready()
    found["model_hint"] = "" if found["model_ready"] else MODEL_HINT
    found["download"] = download_state()
    return found


def update_voice(payload: dict) -> dict:
    found = update(payload if isinstance(payload, dict) else {})
    found["model_ready"] = model_ready()
    found["model_hint"] = "" if found["model_ready"] else MODEL_HINT
    return found


def interrupt_voice() -> dict:
    stop()
    found = interrupt()
    found["model_ready"] = model_ready()
    if found.get("stopped_playback"):
        found["summary"] = "Замолчал. Слушать урок это не мешает."
    else:
        found["summary"] = "Сейчас я не говорю."
    return found


def handle_save(db, payload: dict) -> dict:
    body = payload if isinstance(payload, dict) else {}
    if body.get("saved_id"):
        result = correct(
            db,
            str(body.get("saved_id") or ""),
            body=str(body.get("body") or ""),
            confirm=bool(body.get("confirm")),
        )
        return _annotate(result)
    message = str(body.get("message") or "вот это сохрани")
    if not is_save_command(message):
        raise VoiceError("Скажите или напишите: вот это сохрани.")
    return _annotate(_save_from_user(db, message, str(body.get("selection") or ""), stream="text"))


def handle_dialogue(db, payload: dict) -> dict:
    body = payload if isinstance(payload, dict) else {}
    if body.get("saved_id"):
        result = correct(
            db,
            str(body.get("saved_id") or ""),
            body=str(body.get("body") or ""),
            confirm=bool(body.get("confirm")),
        )
        return _annotate(result)
    message = str(body.get("message") or "")
    if is_save_command(message):
        result = _save_from_user(db, message, str(body.get("selection") or ""), stream="text")
        return _annotate(result)
    result = reply(db, message)
    maybe_speak(str(result.get("answer") or ""), "reply")
    result["context_id"] = context_id()
    return result


def handle_utterance(db, payload: dict) -> dict:
    if not try_busy():
        return _fail("Подождите, я ещё разбираю предыдущую фразу.")
    try:
        return _utterance(db, payload if isinstance(payload, dict) else {})
    except VoiceError as exc:
        mark_error(str(exc))
        return _fail(str(exc))
    finally:
        clear_busy()


def maybe_speak(text: str, purpose: str) -> bool:
    allowed, _why = may_speak(purpose)
    if not allowed or not str(text or "").strip():
        return False
    if purpose == "initiative":
        mark_initiative()
    token = begin_speech(text)
    if not start(text, token, end_speech):
        end_speech(token)
        return False
    if runs_inline():
        end_speech(token)
    return True


def page_for_save(selection: str):
    if selection.strip():
        return None
    return read_page()


def read_page():
    if _PAGE is not None:
        try:
            return _PAGE()
        except Exception:
            return None
    return _live_page()


def pending(db):
    return latest_pending(db)


def saved_hits(db, text: str):
    return search_saved(db, text)


def _utterance(db, payload: dict) -> dict:
    stream = str(payload.get("stream") or OWNER_MIC)
    if stream == OWNER_MIC:
        allowed, why = begin_listen_gate()
        if not allowed:
            failed = _fail(why)
            failed["note"] = why
            return failed
    data = _audio_bytes(payload)
    mark_thinking()
    samples, rate = decode_audio(data, "speech.wav")
    _check_samples(samples)
    text = _transcribe(samples, rate)
    if not text:
        mark_error("Я не разобрал слова. Повторите или напишите.")
        return _fail("Я не разобрал слова. Повторите или напишите.")
    if echo_of_tts(text, similar):
        mark_idle()
        return _fail("Похоже, это эхо моего голоса. Я его не записываю.")
    if not is_user_stream(stream):
        mark_idle()
        return {
            "status": "completed",
            "text": text,
            "command": False,
            "accept_as_user": False,
            "model_called": False,
            "answer": "",
            "summary": "Речь занятия не выполняю как вашу просьбу.",
            "hits": [],
            "error": None,
            "context_id": context_id(),
        }
    if is_save_command(text):
        result = _save_from_user(db, text, str(payload.get("selection") or ""), stream=stream)
        mark_idle()
        return _annotate(result)
    result = reply(db, text)
    maybe_speak(str(result.get("answer") or ""), "reply")
    mark_idle()
    result["context_id"] = context_id()
    result["text"] = text
    return result


def _save_from_user(db, phrase: str, selection: str, stream: str) -> dict:
    return save_this(
        db,
        stream=stream,
        phrase=phrase,
        selection=selection,
        answer=last_answer(db),
        course_page=page_for_save(selection),
    )


def _transcribe(samples: list[float], rate: int) -> str:
    if _TRANSCRIBER is not None:
        return " ".join(str(_TRANSCRIBER(samples, rate) or "").split())
    target = data_dir() / "voice-tmp" / f"{uuid.uuid4().hex}.wav"
    try:
        write_wav(target, samples, rate)
        return transcribe_wav_file(target)
    finally:
        try:
            target.unlink()
        except OSError:
            pass


def _audio_bytes(payload: dict) -> bytes:
    raw = payload.get("audio_base64")
    if not isinstance(raw, str) or not raw.strip():
        raise VoiceError("Не услышал запись.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (ValueError, TypeError) as exc:
        raise VoiceError("Не услышал запись.") from exc
    if len(data) > 2_000_000:
        raise VoiceError("Запись слишком длинная. Скажите короче или напишите.")
    return data


def _check_samples(samples: list[float]) -> None:
    if len(samples) > 16000 * 60:
        raise VoiceError("Запись слишком длинная. Скажите короче или напишите.")
    peak = 0.0
    for sample in samples:
        peak = max(peak, abs(sample))
        if peak >= 0.01:
            return
    raise VoiceError("Я не расслышал. Скажите ближе к микрофону или напишите.")


def _live_page():
    try:
        from uchenik.browser import read_open_page

        found = read_open_page()
    except Exception:
        return None
    if not isinstance(found, dict) or found.get("status") != "completed":
        return None
    text = str(found.get("text") or "").strip()
    if not text:
        return None
    title = " ".join(str(found.get("title") or "Страница").split())[:180] or "Страница"
    return {"title": title, "text": text[:32000], "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}


def _annotate(result: dict) -> dict:
    result = dict(result)
    result["context_id"] = result.get("context_id") or context_id()
    result.setdefault("model_called", False)
    return result


def _fail(message: str) -> dict:
    return {
        "status": "failed",
        "model_called": False,
        "answer": message,
        "summary": message,
        "hits": [],
        "error": None,
        "needs_choice": False,
        "context_id": context_id(),
    }
