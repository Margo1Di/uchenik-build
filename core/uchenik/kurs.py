"""Проход кабинета: опись, видео, расшифровка, предложения.

Окно — уже установленный Chrome или Edge, свой профиль, вход остаётся.
Пароль сюда не приходит и не пишется. Опасные адреса (оплата, выход, удаление)
не открываются. В сохранённом тексте нет token, password, secret, cookie.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from uchenik.browser import (
    PORT,
    _attach,
    _download,
    _goto,
    _page_list,
    classify,
    open_course,
    public_url,
    same_school,
)
from uchenik.paths import data_dir
from uchenik.program import catalog

# Как в старом окне: эти адреса не открываем.
OPASNYE = re.compile(
    r"logout|log-out|signout|sign-out|exit|delete|remove|unsubscribe|"
    r"/pay|payment|checkout|billing|buy|purchase|subscri.*cancel|password",
    re.I,
)
TAINOE = re.compile(r"token|password|secret|cookie|authorization", re.I)
TAINOE_STROKA = re.compile(
    r"(?i)\b(token|password|secret|cookie|authorization)\b\s*[:=]\s*\S+"
)
MIN = re.compile(r"\[(\d{1,2}):(\d{2}):(\d{2})\]")
RAZDELY_S_MINUTOY = ("правила", "чек-лист", "шаблон", "цифры", "микро", "ошибки", "инструмент")
_UROK = re.compile(r"(lesson|lecture|module|lektion|/step/|урок|занят|лекци|модул)", re.I)
_MEDIA = re.compile(r"\.(mp4|m3u8)(\?|$)|kinescope\.io", re.I)

_lock = threading.Lock()
_pause = threading.Event()
_thread: threading.Thread | None = None
_state: dict = {
    "status": "idle",
    "summary": "",
    "lessons": [],
    "offers": [],
}


def dangerous(url: str) -> bool:
    return bool(OPASNYE.search(url or ""))


def zateret(value):
    """Затереть ключи token/password/secret/cookie/authorization, как в старом окне."""
    if isinstance(value, dict):
        return {key: ("***" if TAINOE.search(str(key)) else zateret(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [zateret(item) for item in value]
    return value


def clean_url(url: str) -> str:
    found = public_url(url) or ""
    if not found:
        return ""
    parts = urlsplit(found)
    query = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True) if not TAINOE.search(key)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def scrub_text(text: str) -> str:
    return TAINOE_STROKA.sub(lambda match: match.group(1) + ": ***", text or "")


def norm(text: str) -> list[str]:
    return re.sub(r"[^\wё ]+", " ", (text or "").lower().replace("ё", "е")).split()


def sek_groups(groups) -> int:
    return int(groups[0]) * 3600 + int(groups[1]) * 60 + int(groups[2])


def proverit_vyzhimku(text: str, transcript: str) -> list[str]:
    """Минуты и дословные цитаты. Красный список — выжимку не показываем."""
    lines = []
    for raw in (transcript or "").splitlines():
        mark = MIN.match(raw.strip())
        if mark:
            lines.append((sek_groups(mark.groups()), norm(raw[mark.end():])))
    if not lines and transcript.strip():
        lines.append((0, norm(transcript)))
    end = max((stamp for stamp, _words in lines), default=0)
    starts = sorted({stamp for stamp, _words in lines})
    whole = " " + " ".join(word for _stamp, words in lines for word in words) + " "
    errors = []
    section = ""
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("#") or (line.startswith("**") and line.rstrip().endswith("**")):
            section = line.lower()
            continue
        bullet = re.match(r"^\s*([-*]|\d+[.)])\s+", line)
        minutes = [sek_groups(item) for item in MIN.findall(line)]
        if bullet and any(key in section for key in RAZDELY_S_MINUTOY) and not minutes:
            errors.append(f"стр. {number}: пункт без минуты")
        for stamp in minutes:
            if stamp > end + 5:
                errors.append(f"стр. {number}: минута дальше конца записи")
        for quote in re.findall(r"«([^«»]{8,})»", line):
            words = norm(quote)
            if 2 <= len(words) <= 3:
                if " " + " ".join(words) + " " not in whole:
                    errors.append(f"стр. {number}: короткая цитата не найдена")
                continue
            if len(words) < 4:
                continue
            window = []
            for stamp, line_words in lines:
                if not minutes or any(abs(stamp - item) <= 90 for item in minutes):
                    window.extend(line_words)
            blob = " " + " ".join(window) + " "
            if " " + " ".join(words) + " " not in blob:
                errors.append(f"стр. {number}: цитата не найдена рядом с минутой")
    return errors


def view() -> dict:
    with _lock:
        if _state["status"] == "idle":
            _load()
        return {
            "status": _state["status"],
            "summary": _state["summary"],
            "lessons": list(_state["lessons"]),
            "offers": list(_state["offers"]),
        }


def open_cabinet(url: str) -> dict:
    target = clean_url(url)
    if not target:
        raise ValueError("Нужна обычная ссылка на кабинет.")
    if dangerous(target):
        raise ValueError("Этот адрес не открываю: там оплата, выход или удаление.")
    try:
        _page_list(PORT)
        alive = True
    except OSError:
        alive = False
    if not alive:
        opened = open_course(target)
        if opened.get("status") != "completed":
            _remember(status="failed", summary=opened.get("summary") or "Окно не открылось.", lessons=[], offers=[])
            return view()
        if not _wait_port():
            _remember(status="failed", summary="Окно браузера не ответило.", lessons=[], offers=[])
            return view()
    else:
        session = _attach(PORT)
        try:
            _goto(session, PORT, target)
        finally:
            session.close()
    _remember(
        status="login",
        summary="Окно открыто. Войди сам и нажми «Я вошёл». Пароль я не вижу и не храню.",
        lessons=[],
        offers=[],
    )
    return view()


def entered() -> dict:
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return view_locked()
    try:
        session = _attach(PORT)
    except (OSError, IndexError, RuntimeError):
        _remember(status="failed", summary="Сначала нажми «Пройти курс» и дождись окна.", lessons=[], offers=[])
        return view()
    try:
        snap = _snap(session)
    finally:
        session.close()
    if not snap:
        _remember(status="failed", summary="Страница кабинета не прочиталась.", lessons=[], offers=[])
        return view()
    if snap.get("locked"):
        _remember(status="login", summary="На экране ещё вход. Войди сам и снова нажми «Я вошёл».", lessons=[], offers=[])
        return view()
    _pause.clear()
    _remember(status="working", summary="Собираю опись и смотрю уроки.", lessons=[], offers=[])
    _thread = threading.Thread(target=_walk, name="uchenik-kurs", daemon=True)
    _thread.start()
    return view()


def set_pause(paused: bool) -> dict:
    if paused:
        _pause.set()
        with _lock:
            if _state["status"] == "working":
                _state["summary"] = "Пауза. Нажми «Дальше», когда можно продолжать."
                _state["status"] = "paused"
                _save()
    else:
        _pause.clear()
        with _lock:
            if _state["status"] == "paused":
                _state["status"] = "working"
                _state["summary"] = "Снова смотрю уроки."
                _save()
    return view()


def adopt(offer_id: str) -> dict:
    with _lock:
        offer = next((item for item in _state["offers"] if item.get("id") == offer_id), None)
        if offer is None:
            raise ValueError("Такого предложения нет.")
        if offer.get("state") == "off":
            return view_locked()
        path = _offer_path(offer)
        if path.exists():
            offer["state"] = "in"
            _save()
            return view_locked()
        body = (
            f"# {offer.get('lesson') or 'Урок'}\n\n"
            f"Минута {offer.get('minute') or '0:00'}.\n\n"
            f"{offer.get('text') or ''}\n"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(scrub_text(body), encoding="utf-8")
        offer["state"] = "in"
        _save()
        title = str(offer.get("lesson") or "Урок")
        text = scrub_text(body)
    from uchenik.store import add_document, connect

    db = connect()
    try:
        add_document(db, path.name, title[:180], text)
        db.commit()
    finally:
        db.close()
    return view()


def drop(offer_id: str) -> dict:
    with _lock:
        offer = next((item for item in _state["offers"] if item.get("id") == offer_id), None)
        if offer is None:
            raise ValueError("Такого предложения нет.")
        offer["state"] = "off"
        _save()
        return view_locked()


def view_locked() -> dict:
    return {
        "status": _state["status"],
        "summary": _state["summary"],
        "lessons": list(_state["lessons"]),
        "offers": list(_state["offers"]),
    }


def _walk() -> None:
    session = None
    try:
        session = _attach(PORT)
        first = _snap(session)
        if not first or first.get("locked"):
            _remember(status="login", summary="Вход ещё на экране. Войди сам и нажми «Я вошёл».", lessons=[], offers=[])
            return
        origin = clean_url(str(first.get("url") or ""))
        links = _lesson_links(origin, first.get("anchors") or [])
        if not links:
            links = [origin]
        lessons = []
        for index, link in enumerate(links[:12], 1):
            _wait_if_paused()
            if clean_url(str((first if index == 1 else {}).get("url") or "")) == link:
                snap = first
            else:
                _goto(session, PORT, link)
                snap = _snap(session)
            if not snap or snap.get("locked") or dangerous(str(snap.get("url") or "")):
                continue
            lesson = _one_lesson(session, snap, index)
            if lesson:
                lessons.append(lesson)
                _remember(status="working", summary=f"Уроков в описи: {len(lessons)}.", lessons=lessons, offers=[])
        offers = _offers(lessons)
        summary = f"Опись готова: уроков {len(lessons)}."
        if not any(item.get("transcript") for item in lessons):
            summary += " Речи в видео не услышал."
        elif not _has_key():
            summary += " Выжимку нейросетью сделаю, когда будет твой ключ. Предложения уже можно разобрать."
        _remember(status="ready", summary=summary, lessons=lessons, offers=offers)
    except Exception:
        _remember(status="failed", summary="Проход остановился. Открой кабинет ещё раз.", lessons=[], offers=[])
    finally:
        if session is not None:
            try:
                session.call("Browser.close", {}, timeout=5)
            except Exception:
                pass
            try:
                session.close()
            except Exception:
                pass


def _one_lesson(session, snap: dict, index: int) -> dict | None:
    title = scrub_text(str(snap.get("title") or f"Урок {index}"))[:180] or f"Урок {index}"
    url = clean_url(str(snap.get("url") or ""))
    materials = []
    plan = classify(url or "http://127.0.0.1/", snap.get("anchors") or [])
    for item in plan.get("materials") or []:
        name = scrub_text(str(item.get("name") or "материал"))[:120]
        if name:
            materials.append(name)
    media = _media_urls(snap)
    transcript = ""
    minute = "0:00"
    frame = ""
    for media_url in media:
        if dangerous(media_url):
            continue
        heard = _hear(session, media_url, index)
        if heard:
            transcript = heard
            break
    if not transcript:
        transcript = _hear_player(session)
    transcript = scrub_text(transcript)[:20000]
    if transcript:
        minute = "0:00"
    try:
        shot = session.call("Page.captureScreenshot", {"format": "png"}, timeout=15)
        data = (shot.get("result") or {}).get("data") or ""
        if data:
            folder = data_dir() / "kurs" / "frames"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"urok-{index}.png"
            path.write_bytes(base64.b64decode(data))
            frame = path.name
    except Exception:
        frame = ""
    if not title and not transcript:
        return None
    return {
        "id": str(index),
        "title": title,
        "url": url,
        "minute": minute,
        "materials": materials[:12],
        "transcript": transcript,
        "frame": frame,
    }


def _media_urls(snap: dict) -> list[str]:
    found = []
    for raw in list(snap.get("videos") or []) + list(snap.get("iframes") or []) + list(snap.get("net") or []):
        url = clean_url(str(raw))
        if url and _MEDIA.search(url) and url not in found:
            found.append(url)
    return found


def _hear(session, media_url: str, index: int) -> str:
    if "kinescope.io" in media_url and not media_url.lower().split("?", 1)[0].endswith((".mp4", ".m3u8")):
        return _ytdlp(media_url, index)
    if media_url.lower().split("?", 1)[0].endswith(".m3u8"):
        return _ytdlp(media_url, index)
    try:
        got = _download(session, media_url)
    except (OSError, RuntimeError, ValueError, TimeoutError):
        return ""
    if not got or not got.get("data"):
        return ""
    return _transcribe_bytes(got["data"], f"urok-{index}.mp4")


def _ytdlp(url: str, index: int) -> str:
    exe = shutil.which("yt-dlp")
    if not exe:
        return ""
    folder = data_dir() / "kurs" / "media"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"urok-{index}.media"
    try:
        subprocess.run(
            [exe, "-f", "ba/b", "-o", str(target) + ".%(ext)s", "--no-playlist", url],
            timeout=120,
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    files = sorted(folder.glob(f"urok-{index}.media.*"))
    if not files:
        return ""
    try:
        data = files[0].read_bytes()
    except OSError:
        return ""
    return _transcribe_bytes(data, files[0].name)


def _hear_player(session) -> str:
    """Нет файла — включить плеер и снять звук так же, как на вебинаре (Windows)."""
    try:
        from uchenik.loopback import sound_status, start_listen, stop_listen
    except Exception:
        return ""
    if sound_status().get("source") != "wasapi":
        return ""
    try:
        session.evaluate("(() => { const node = document.querySelector('video,audio'); if (node) { node.muted = false; node.play(); } return 1; })()")
        start_listen()
        time.sleep(12)
        stopped = stop_listen()
    except Exception:
        return ""
    return stopped if isinstance(stopped, str) else ""


def _transcribe_bytes(data: bytes, name: str) -> str:
    try:
        from uchenik.voice.audio import decode_audio, write_wav
        from uchenik.voice.engine import transcribe_wav_file
        from uchenik.voice.model import model_ready
    except Exception:
        return ""
    if not model_ready():
        return ""
    try:
        samples, rate = decode_audio(data, name)
        folder = data_dir() / "kurs" / "media"
        folder.mkdir(parents=True, exist_ok=True)
        wav = folder / "sluh.wav"
        write_wav(wav, samples, rate)
        text = transcribe_wav_file(wav)
    except Exception:
        return ""
    finally:
        try:
            wav = data_dir() / "kurs" / "media" / "sluh.wav"
            if wav.is_file():
                wav.unlink()
        except OSError:
            pass
    cleaned = " ".join(text.split())
    if not cleaned:
        return ""
    return "[00:00:00] " + cleaned


def _offers(lessons: list[dict]) -> list[dict]:
    cards = catalog().get("lessons") or []
    offers = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        agent_id = str(card.get("id") or "")
        agent = str(card.get("title") or agent_id)
        if not agent_id:
            continue
        for lesson in lessons:
            quote = _quote(lesson.get("transcript") or "")
            text = _offer_text(agent, lesson, quote)
            offers.append(
                {
                    "id": f"{agent_id}-{lesson.get('id')}",
                    "agent_id": agent_id,
                    "agent": agent,
                    "lesson_id": str(lesson.get("id") or ""),
                    "lesson": lesson.get("title") or "Урок",
                    "minute": lesson.get("minute") or "0:00",
                    "url": lesson.get("url") or "",
                    "text": text,
                    "state": "",
                }
            )
    return offers


def _offer_text(agent: str, lesson: dict, quote: str) -> str:
    base = f"В «{agent}» можно взять из урока «{lesson.get('title') or 'Урок'}»."
    if quote:
        base += f" На минуте {lesson.get('minute') or '0:00'} сказано: «{quote}»."
    summary = _neural(lesson.get("transcript") or "", str(lesson.get("title") or ""))
    if summary:
        return summary
    return base


def _neural(transcript: str, title: str) -> str:
    if not transcript or not _has_key():
        return ""
    try:
        from uchenik.dialogue import openai_complete
        from uchenik.settings import load_public, read_key
    except Exception:
        return ""
    public = load_public()
    key = read_key()
    prompt = (
        "Сделай короткую выжимку урока по-русски, на ты. "
        "В каждом пункте раздела правила поставь минуту [чч:мм:сс] и дословную цитату в «ёлочках» из расшифровки. "
        "Ничего не выдумывай.\n\n"
        f"Урок: {title}\n{transcript[:12000]}"
    )
    try:
        text = openai_complete(
            public["base_url"],
            key,
            public["model"],
            [{"role": "user", "content": prompt}],
        )
    except Exception:
        return ""
    text = scrub_text(text or "").strip()
    if not text or proverit_vyzhimku(text, transcript):
        return ""
    return text[:4000]


def _has_key() -> bool:
    try:
        from uchenik.settings import load_public, read_key
    except Exception:
        return False
    public = load_public()
    return bool(public.get("key_set") and public.get("base_url") and public.get("model") and read_key())


def _quote(transcript: str) -> str:
    words = [word for word in re.sub(r"\[[^\]]+\]", " ", transcript).split() if word]
    if len(words) < 4:
        return ""
    return " ".join(words[:8])


def _lesson_links(origin: str, anchors: list) -> list[str]:
    plan = classify(origin or "http://127.0.0.1/", anchors)
    found = []
    for href in plan.get("lessons") or []:
        clean = clean_url(href)
        if clean and not dangerous(clean) and clean not in found:
            found.append(clean)
    if len(found) >= 2:
        return found
    for anchor in anchors or []:
        if not isinstance(anchor, dict):
            continue
        href = clean_url(str(anchor.get("href") or ""))
        text = str(anchor.get("text") or "")
        if not href or dangerous(href) or not same_school(origin, href):
            continue
        if _UROK.search(href) or _UROK.search(text):
            if href not in found:
                found.append(href)
    return found


_SNAP = r"""
(() => {
  const root = document.querySelector("article, main, [role=main]") || document.body;
  const box = root.cloneNode(true);
  box.querySelectorAll("script,style,noscript,input").forEach((node) => node.remove());
  const anchors = [...document.querySelectorAll("a[href]")].slice(0, 400).map((node) => ({
    href: node.href,
    text: (node.innerText || "").replace(/\s+/g, " ").trim().slice(0, 180),
    download: node.hasAttribute("download")
  }));
  const videos = [...document.querySelectorAll("video")].map((node) => node.currentSrc || node.src || "").filter(Boolean);
  document.querySelectorAll("video source").forEach((node) => { if (node.src) videos.push(node.src); });
  const iframes = [...document.querySelectorAll("iframe")].map((node) => node.src || "").filter((src) => /kinescope|m3u8|mp4/i.test(src));
  const net = performance.getEntriesByType("resource").map((item) => item.name).filter((name) => /\.mp4|\.m3u8|kinescope/i.test(name));
  return {
    title: (document.title || "").slice(0, 180),
    url: location.href,
    locked: !!document.querySelector("input[type=password]"),
    anchors, videos, iframes, net
  };
})()
"""


def _snap(session) -> dict | None:
    try:
        value = session.evaluate(_SNAP)
    except (OSError, RuntimeError, ValueError, TimeoutError):
        return None
    return value if isinstance(value, dict) else None


def _wait_if_paused() -> None:
    while _pause.is_set():
        time.sleep(0.4)


def _wait_port() -> bool:
    for _ in range(40):
        try:
            _page_list(PORT)
            return True
        except OSError:
            time.sleep(0.25)
    return False


def _offer_path(offer: dict) -> Path:
    agent = re.sub(r"[^\wЁё-]+", "-", str(offer.get("agent_id") or "agent"), flags=re.UNICODE).strip("-")[:40] or "agent"
    lesson = re.sub(r"[^\wЁё-]+", "-", str(offer.get("lesson_id") or "urok"), flags=re.UNICODE).strip("-")[:40] or "urok"
    root = (data_dir() / "agents" / agent).resolve()
    base = (data_dir() / "agents").resolve()
    root.relative_to(base)
    return root / f"iz-kursa-{lesson}.md"


def _remember(status: str, summary: str, lessons: list, offers: list) -> None:
    with _lock:
        _state["status"] = status
        _state["summary"] = summary
        _state["lessons"] = lessons
        _state["offers"] = offers
        _save()


def _save() -> None:
    path = data_dir() / "kurs" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"status": _state["status"], "summary": _state["summary"], "lessons": _state["lessons"], "offers": _state["offers"]}, ensure_ascii=False),
        encoding="utf-8",
    )


def _load() -> None:
    path = data_dir() / "kurs" / "state.json"
    if not path.is_file() or path.is_symlink():
        return
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(found, dict):
        return
    _state["status"] = str(found.get("status") or "idle")
    _state["summary"] = str(found.get("summary") or "")
    _state["lessons"] = found.get("lessons") if isinstance(found.get("lessons"), list) else []
    _state["offers"] = found.get("offers") if isinstance(found.get("offers"), list) else []
