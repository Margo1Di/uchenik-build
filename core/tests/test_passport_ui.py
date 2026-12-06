"""Кабинет и плавающее окно по визуальному паспорту. Синтетическая проверка, не живая приёмка."""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-passport-")
os.environ.pop("UCHENIK_TOKEN", None)

from uchenik.server import Handler, LoopbackServer  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "ui"
CHROME = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
NAV = ["Главная", "Обучение", "Общение", "Знания", "Заметки", "Навыки", "Развитие", "Настройки"]


class PassportMarkupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (UI / "index.html").read_text(encoding="utf-8")
        cls.css = (UI / "style.css").read_text(encoding="utf-8")
        cls.js = (UI / "app.js").read_text(encoding="utf-8")
        cls.float = (UI / "float.html").read_text(encoding="utf-8")
        cls.rust = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")

    def test_home_has_three_entries_and_eight_sections(self):
        self.assertIn("Чему сегодня учимся?", self.html)
        self.assertNotIn("Что делать сейчас", self.html)
        self.assertNotIn('id="lesson-float"', self.html)
        self.assertNotIn("0.1.9", self.html)
        self.assertIn('id="app-version"', self.html)
        self.assertIn("Учись новому вместе", self.html)
        self.assertNotIn("Изучайте", self.html)
        self.assertIn("Начать совместное обучение", self.html)
        self.assertIn('id="start-together"', self.html)
        self.assertIn("Передать материалы", self.html)
        self.assertIn("Поручить обучение", self.html)
        for label in NAV:
            self.assertIn(f">{label}</a>", self.html)
        self.assertIn(">Деятельность</button>", self.html)
        self.assertIn('id="notes"', self.html)
        self.assertIn('id="skills"', self.html)
        self.assertIn('id="development"', self.html)
        self.assertIn('id="chat"', self.html)

    def test_wizard_order_and_sticky_bar(self):
        self.assertIn("ШАГ 1 ИЗ 6", self.html)
        for step in ("Устройство", "Разрешить микрофон", "Тихий режим", "Пропустить", "Можно начинать"):
            self.assertIn(step, self.html)
        self.assertLess(self.html.index('id="wizard-1"'), self.html.index('id="wizard-2"'))
        self.assertLess(self.html.index('id="wizard-2"'), self.html.index('id="wizard-3"'))
        self.assertLess(self.html.index('id="wizard-3"'), self.html.index('id="wizard-4"'))
        self.assertLess(self.html.index('id="wizard-4"'), self.html.index('id="wizard-5"'))
        self.assertLess(self.html.index('id="wizard-5"'), self.html.index('id="wizard-6"'))
        self.assertLess(self.html.index("Устройство"), self.html.index('id="wizard-key"'))
        self.assertLess(self.html.index('id="wizard-key"'), self.html.index("Разрешить микрофон"))
        self.assertLess(self.html.index("Разрешить микрофон"), self.html.index("Тихий режим"))
        self.assertIn("#wizard-bar{position:sticky", self.css)
        self.assertIn("#wizard-bar{position:fixed", self.css)
        self.assertIn(".btn.back{position:sticky", self.css)
        self.assertGreaterEqual(self.html.count("← Назад"), 9)
        self.assertIn("Дальше", self.html)
        self.assertIn("paintStepBar", self.js)

    def test_float_is_native_panel_not_html_card(self):
        self.assertIn("Ученик · Учимся вместе", self.float)
        self.assertIn("width: 320px", self.float)
        for word in ("Слышу", "Вижу", "Запоминаю", "Написать Ученику", "Микрофон", "Сохранить мысль", "Тихий режим", "Пауза", "Стоп", "Завершить"):
            self.assertIn(word, self.float)
        self.assertIn("data-tauri-drag-region", self.float)
        self.assertIn("float_compact", self.float)
        self.assertIn("float_restore", self.float)
        self.assertIn('title("Ученик · Учимся вместе")', self.rust)
        self.assertIn("inner_size(320.0, 460.0)", self.rust)
        self.assertIn("fn float_on_top_allowed", self.rust)
        self.assertIn('Some("win+mac")', self.rust)
        self.assertIn('windows_subsystem = "windows"', self.rust)
        self.assertNotIn("always_on_top(true)", self.rust)

    def test_notes_can_be_edited_bound_and_deleted(self):
        for word in ("Найти заметку", "Сохранить заметку", "Привязать к записи", "Удалить"):
            self.assertIn(word, self.html)
        self.assertIn("/revisions", self.js)
        self.assertIn("source_refs", self.js)
        self.assertIn("/delete", self.js)

    def test_ci_keeps_gui_subsystem_check_and_screen_artifacts(self):
        subsystem = (ROOT / "probes" / "check-subsystem.py").read_text(encoding="utf-8")
        self.assertIn("CONSOLE_EXE", subsystem)
        self.assertIn("uchenik.exe", subsystem)
        self.assertIn("uchenik-core", subsystem)
        workflow = (ROOT / ".github" / "workflows" / "core-installer.yml").read_text(encoding="utf-8")
        windows = (ROOT / "probes" / "capture-window.ps1").read_text(encoding="utf-8")
        mac = (ROOT / "probes" / "capture-window.sh").read_text(encoding="utf-8")
        for name in ("app-home-ready.png", "app-wizard.png", "app-home-dark.png", "app-home-1024.png", "app-float.png", "app-notes.png", "app-skills.png", "app-development.png"):
            self.assertIn(name, workflow)
        for page in ("wizard", "home-dark", "home-1024", "float", "notes", "skills", "development"):
            self.assertIn(page, windows)
            self.assertIn(page, mac)


class PassportFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LoopbackServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, method, path, body=None, key=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, method=method)
        from uchenik.auth import token_for

        request.add_header("Authorization", "Bearer " + token_for("human"))
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if key:
            request.add_header("Idempotency-Key", key)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def test_pages_and_streams_come_from_the_running_core(self):
        with urllib.request.urlopen(self.url + "/") as response:
            page = response.read().decode()
        self.assertIn("Чему сегодня учимся?", page)
        with urllib.request.urlopen(self.url + "/float.html") as response:
            floating = response.read().decode()
        self.assertIn("Учимся вместе", floating)
        self.assertIn("/v1/webinar", floating)
        status, health = self.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["name"], "uchenik")
        status, streams = self.call("GET", "/v1/webinar")
        self.assertEqual(status, 200)
        self.assertIn("hear", streams)
        self.assertIn("see", streams)
        self.assertIn("remember", streams)
        status, missing = self.call("POST", "/v1/highlights", {"text": ""})
        self.assertEqual(status, 400)
        self.assertIn("мысл", missing["error"].lower())

    def test_note_roundtrip_edit_bind_delete(self):
        status, saved = self.call("POST", "/v1/imports", {"files": [{"name": "урок.md", "text": "Материал урока про визуальную иерархию и демонстрацию метода на занятии."}]})
        self.assertEqual(status, 200)
        self.assertGreater(saved["saved"], 0)
        status, noted = self.call("POST", "/v1/imports", {"files": [{"name": "заметка.txt", "text": "Личная пометка к уроку про иерархию."}]})
        self.assertEqual(status, 200)
        self.assertEqual(noted["saved"], 1)
        status, listed = self.call("GET", "/v1/knowledge?kind=note")
        self.assertEqual(status, 200)
        notes = listed["data"]["articles"]
        self.assertTrue(notes)
        note = notes[0]
        status, material = self.call("GET", "/v1/knowledge?kind=concept")
        self.assertEqual(status, 200)
        others = [item for item in material["data"]["articles"] if item["id"] != note["id"]]
        if not others:
            status, material = self.call("GET", "/v1/knowledge")
            others = [item for item in material["data"]["articles"] if item["id"] != note["id"]]
        self.assertTrue(others)
        status, revised = self.call(
            "POST",
            f"/v1/knowledge/{note['id']}/revisions",
            {"expected_version": note["version"], "body": "Исправленная пометка про иерархию.", "source_refs": [others[0]["id"]]},
            key="11111111-1111-4111-8111-111111111111",
        )
        self.assertEqual(status, 200, revised)
        self.assertTrue(any(link["id"] == others[0]["id"] for link in revised["data"]["links"]))
        version = revised["data"]["current_version"]
        status, denied = self.call(
            "POST",
            f"/v1/knowledge/{note['id']}/delete",
            {"expected_version": version},
            key="22222222-2222-4222-8222-222222222222",
        )
        self.assertEqual(status, 400)
        nonce = denied["data"]["confirmation"]
        status, deleted = self.call(
            "POST",
            f"/v1/knowledge/{note['id']}/delete",
            {"expected_version": version, "confirmation": nonce},
            key="33333333-3333-4333-8333-333333333333",
        )
        self.assertEqual(status, 200, deleted)
        self.assertTrue(deleted["data"]["deleted"])


class Cdp:
    def __init__(self, url: str):
        hostport, path = url.split("://", 1)[1].split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET /{path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        data = b""
        while b"\r\n\r\n" not in data:
            data += self.sock.recv(4096)
        self.buf = b""
        self.nid = 0

    def call(self, method, params=None, wait=8):
        self.nid += 1
        ident = self.nid
        payload = json.dumps({"id": ident, "method": method, "params": params or {}}).encode()
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x81])
        if length < 126:
            header.append(0x80 | length)
        else:
            header.append(0x80 | 126)
            header.extend(length.to_bytes(2, "big"))
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)
        deadline = time.time() + wait
        while time.time() < deadline:
            message = self._read()
            if message is None:
                continue
            body = json.loads(message)
            if body.get("id") == ident:
                return body
        raise TimeoutError(method)

    def _read(self):
        while True:
            if len(self.buf) >= 2:
                length = self.buf[1] & 127
                start = 2
                if length == 126 and len(self.buf) >= 4:
                    length = int.from_bytes(self.buf[2:4], "big")
                    start = 4
                elif length == 127 and len(self.buf) >= 10:
                    length = int.from_bytes(self.buf[2:10], "big")
                    start = 10
                if len(self.buf) >= start + length:
                    frame = self.buf[start : start + length]
                    self.buf = self.buf[start + length :]
                    if self.buf and self.buf[0] & 15 == 1 or True:
                        return frame.decode()
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("cdp closed")
            self.buf += chunk


class PassportViewportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CHROME:
            raise unittest.SkipTest("нет Chrome для снимка экрана")
        cls.server = LoopbackServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.shots = Path(tempfile.mkdtemp(prefix="uchenik-ui-shots-"))
        cls.port = 9333
        cls.profile = tempfile.mkdtemp(prefix="uchenik-chrome-")
        cls.chrome = subprocess.Popen(
            [
                CHROME,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--no-first-run",
                "--hide-scrollbars",
                f"--user-data-dir={cls.profile}",
                f"--remote-debugging-port={cls.port}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 20
        page = None
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/json/list", timeout=1) as response:
                    found = json.loads(response.read().decode())
                if found:
                    page = found[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.2)
        if not page:
            cls.chrome.kill()
            raise RuntimeError("Chrome не открыл отладку")
        cls.cdp = Cdp(page)
        cls.cdp.call("Page.enable")
        cls.cdp.call("Runtime.enable")
        from uchenik.auth import token_for

        # Окно Tauri получает секрет через session_token; в браузере проверки кладём его так же до загрузки страницы.
        cls.cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": "window.__UCHENIK_TOKEN__ = " + json.dumps(token_for("human")) + ";"})

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "server", None):
            cls.server.shutdown()
            cls.server.server_close()
        cdp = getattr(cls, "cdp", None)
        if cdp:
            try:
                cdp.sock.close()
            except Exception:
                pass
        chrome = getattr(cls, "chrome", None)
        if chrome and chrome.poll() is None:
            chrome.kill()
            chrome.wait(timeout=5)

    def layout(self, width, height, url, name, scale=1):
        self.cdp.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False},
        )
        self.cdp.call("Page.navigate", {"url": url})
        payload = None
        deadline = time.time() + 8
        while time.time() < deadline:
            result = self.cdp.call(
                "Runtime.evaluate",
                {"expression": "document.getElementById('layout-probe') && document.getElementById('layout-probe').textContent", "returnByValue": True},
            )
            value = ((result.get("result") or {}).get("result") or {}).get("value")
            if value:
                payload = json.loads(value)
                break
            time.sleep(0.2)
        self.assertIsNotNone(payload, url)
        shot = self.cdp.call("Page.captureScreenshot", {"format": "png"})
        raw = base64.b64decode(shot["result"]["data"])
        path = self.shots / f"{name}.png"
        path.write_bytes(raw)
        self.assertGreater(path.stat().st_size, 5000)
        return payload

    def test_home_fits_small_window_and_both_themes(self):
        cases = [
            (1440, 900, 1, "light", "home-1440"),
            (1024, 640, 1, "light", "home-1024"),
            (819, 512, 1, "light", "home-125"),
            (683, 427, 1, "light", "home-150"),
            (1024, 640, 1.25, "light", "home-1024-dpr-125"),
            (1024, 640, 1.5, "light", "home-1024-dpr-150"),
            (1024, 640, 1, "dark", "home-dark"),
        ]
        for width, height, scale, theme, name in cases:
            payload = self.layout(width, height, f"{self.url}/?page=home&ready=1&theme={theme}&probe=layout", name, scale)
            self.assertFalse(payload["overflow"], payload)
            self.assertTrue(payload["barVisible"], payload)
            self.assertTrue(payload["composerVisible"] or payload["talkVisible"], payload)
            self.assertTrue(payload["startVisible"], payload)
            if height >= 600:
                self.assertTrue(payload["chooseVisible"], payload)
                self.assertTrue(payload["assignVisible"], payload)
            self.assertFalse(payload["chooseCut"], payload)
            self.assertFalse(payload["assignCut"], payload)
            self.assertFalse(payload["composerCut"], payload)
            if height >= 640 and scale == 1:
                self.assertTrue(payload["composerVisible"], payload)
                self.assertFalse(payload["composerCut"], payload)
                self.assertTrue(payload["version"], payload)
            self.assertTrue(payload["hero"], payload)
            self.assertEqual(payload["nav"], NAV)
            self.assertFalse(payload["lessonFloat"])
            self.assertNotIn("Знакомство", payload.get("where", ""))

    def test_wizard_and_float_keep_controls_in_view(self):
        wizard = self.layout(1024, 640, f"{self.url}/?page=home&wizard=1&theme=light&probe=layout", "wizard-1024")
        self.assertFalse(wizard["overflow"], wizard)
        self.assertTrue(wizard["barVisible"], wizard)
        self.assertTrue(wizard["wizard"], wizard)
        floating = self.layout(360, 560, f"{self.url}/float.html?theme=light&probe=layout", "float-320")
        self.assertFalse(floating["overflow"], floating)
        self.assertTrue(floating["stopVisible"], floating)
        self.assertTrue(floating["sameRow"], floating)
        self.assertTrue(floating["pauseBelow"], floating)
        self.assertTrue(floating["equal"], floating)
        self.assertGreaterEqual(floating["width"], 300)
        self.assertLessEqual(floating["width"], 320)
        self.assertIn("Учимся вместе", floating["title"])


if __name__ == "__main__":
    unittest.main()
