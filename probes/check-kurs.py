"""Собранное окно: вход в учебный кабинет, два урока, речь, предложения."""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

PAGE = """<!DOCTYPE html><meta charset="utf-8"><title>{title}</title>
<main>
<h1>{title}</h1>
{body}
</main>
"""


def mp4_from_wav(wav: Path, mp4: Path) -> None:
    import av

    source = av.open(str(wav))
    output = av.open(str(mp4), "w")
    stream = output.add_stream("aac", rate=source.streams.audio[0].rate)
    for frame in source.decode(audio=0):
        frame.pts = None
        for packet in stream.encode(frame):
            output.mux(packet)
    for packet in stream.encode(None):
        output.mux(packet)
    output.close()
    source.close()


class Cabinet(BaseHTTPRequestHandler):
    media = b""

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/speech.mp4":
            body, kind = self.media, "video/mp4"
        elif path == "/vhod":
            body = PAGE.format(
                title="Вход",
                body="""<form>
                  <label>Имя <input id="imya" name="name"></label>
                  <label>Пароль <input id="parol" type="password" name="password"></label>
                  <button type="submit">Войти</button>
                </form>
                <script>
                  document.querySelector("form").onsubmit = (event) => {
                    event.preventDefault();
                    if (document.querySelector("#parol").value) location.href = "/kabinet";
                  };
                </script>""",
            ).encode("utf-8")
            kind = "text/html; charset=utf-8"
        elif path == "/kabinet":
            body = PAGE.format(
                title="Кабинет",
                body="""<nav>
                  <a href="/urok/1">Урок 1. Привет</a>
                  <a href="/urok/2">Урок 2. Дальше</a>
                </nav>""",
            ).encode("utf-8")
            kind = "text/html; charset=utf-8"
        elif path == "/urok/1":
            body = PAGE.format(title="Урок 1. Привет", body='<video src="/speech.mp4"></video><p>Первый урок.</p>').encode("utf-8")
            kind = "text/html; charset=utf-8"
        elif path == "/urok/2":
            body = PAGE.format(title="Урок 2. Дальше", body='<video src="/speech.mp4"></video><p>Второй урок.</p>').encode("utf-8")
            kind = "text/html; charset=utf-8"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def post(url: str, payload: dict, timeout: int = 30) -> dict:
    import urllib.request

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def get(url: str) -> dict:
    import urllib.request

    with urllib.request.urlopen(url, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def fill_login() -> None:
    from uchenik.browser import PORT, _attach

    for _ in range(50):
        try:
            session = _attach(PORT)
            locked = session.evaluate("!!document.querySelector('input[type=password]')")
            if locked:
                session.evaluate(
                    "(() => { document.querySelector('#imya').value='ученик';"
                    " document.querySelector('#parol').value='prohod';"
                    " document.querySelector('form').requestSubmit(); return 1; })()"
                )
                session.close()
                return
            session.close()
        except Exception:
            pass
        time.sleep(0.4)
    raise SystemExit("LOGIN_FIELD_MISSING")


def wait_inside() -> None:
    from uchenik.browser import PORT, _attach

    for _ in range(40):
        try:
            session = _attach(PORT)
            locked = session.evaluate("!!document.querySelector('input[type=password]')")
            url = str(session.evaluate("location.href") or "")
            session.close()
            if not locked and "/kabinet" in url:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise SystemExit("STILL_ON_LOGIN")


def main() -> int:
    wav = ROOT / "core" / "tests" / "fixtures" / "ru-short.wav"
    if not wav.is_file():
        print("WAV_MISSING")
        return 1
    mp4 = ROOT / "probes" / "speech.mp4"
    mp4_from_wav(wav, mp4)
    Cabinet.media = mp4.read_bytes()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Cabinet)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    core = "http://127.0.0.1:8765"
    try:
        opened = post(core + "/v1/kurs", {"url": f"http://127.0.0.1:{port}/vhod"})
        if opened.get("status") == "failed":
            print("CABINET_CLOSED", opened.get("summary"))
            return 1
        fill_login()
        wait_inside()
        post(core + "/v1/kurs", {"entered": True})
        data = {}
        for _ in range(90):
            time.sleep(2)
            data = get(core + "/v1/kurs")
            lessons = data.get("lessons") or []
            heard = [item for item in lessons if str(item.get("transcript") or "").strip()]
            offers = data.get("offers") or []
            if data.get("status") == "ready" and len(lessons) >= 2 and heard and offers:
                print(f"KURS {len(lessons)} HEARD {len(heard)} OFFERS {len(offers)}")
                return 0
            if data.get("status") in {"failed", "login"}:
                print("KURS_FAILED", data.get("status"), data.get("summary"))
                return 1
        print("KURS_TIMEOUT", data.get("status"), data.get("summary"), len(data.get("lessons") or []))
        return 1
    finally:
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
