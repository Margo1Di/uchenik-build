from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("UCHENIK_HOME", tempfile.mkdtemp(prefix="uchenik-test-"))

from uchenik.browser import classify, find_browser, material_name, read_course  # noqa: E402
from uchenik.learn import import_course  # noqa: E402
from uchenik.store import connect, list_documents, search  # noqa: E402

PROGRAM = """<!doctype html><html><head><title>Программа курса</title></head><body>
<main>
<h1>Программа</h1>
<p>Список уроков школы для чтения целиком.</p>
<a href="/lesson/1">Урок 1. Порог</a>
<a href="/lesson/2">Урок 2. Лазурь</a>
<a href="/logout">Выйти</a>
<a href="https://evil.example/lesson/9">Чужой урок</a>
<a href="https://user:secret@127.0.0.1/lesson/3">Плохая ссылка</a>
</main></body></html>"""

LESSON_1 = """<!doctype html><html><head><title>Урок 1</title></head><body>
<main>
<p>Порог семнадцать относится к демонстрации курса и должен найтись поиском.</p>
<a href="/files/note.txt" download>Конспект урока</a>
<a href="/files/slide.pdf">Слайд</a>
<a href="/lesson/2">Следующий</a>
<input type="password" value="secret-pass">
</main></body></html>"""

LESSON_2 = """<!doctype html><html><head><title>Урок 2</title></head><body>
<main><p>Лазурь встречалась на второй панели курса.</p>
<a href="https://cdn.example/pl/fileservice/user/file/download/h/abcdef0123456789?sig=secret-token">Чужой файл</a>
</main></body></html>"""

NOTE = "Заметка порога для поиска по материалам.\n"
PDF = b"%PDF-1.4\n% not text\n"


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        body = {
            "/program": PROGRAM.encode(),
            "/lesson/1": LESSON_1.encode(),
            "/lesson/2": LESSON_2.encode(),
            "/files/note.txt": NOTE.encode(),
            "/files/slide.pdf": PDF,
        }.get(self.path.split("?", 1)[0])
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        mime = "text/plain" if self.path.endswith(".txt") else "text/html"
        if self.path.endswith(".pdf"):
            mime = "application/pdf"
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class CoursePlanTests(unittest.TestCase):
    def test_plan_stays_on_the_school_and_hides_secrets(self):
        page = "https://school.example/program"
        anchors = [
            {"href": "https://school.example/teach/control/lesson/view/id/1", "text": "Урок 1"},
            {"href": "https://school.example/teach/control/lesson/view/id/2", "text": "Урок 2"},
            {"href": "https://school.example/logout", "text": "Выйти"},
            {"href": "https://evil.example/lesson/9", "text": "Чужой урок"},
            {"href": "https://user:secret@school.example/lesson/3", "text": "С паролем"},
            {"href": "https://school.example/lesson/4?password=secret-pass", "text": "Урок"},
            {"href": "https://fs.school.example/pl/fileservice/user/file/download/h/abcdef0123456789abcdef0123456789?sig=secret-token", "text": "Конспект"},
        ]
        plan = classify(page, anchors)
        self.assertEqual(
            plan["lessons"],
            [
                "https://school.example/teach/control/lesson/view/id/1",
                "https://school.example/teach/control/lesson/view/id/2",
            ],
        )
        self.assertFalse(any("evil.example" in item for item in plan["lessons"]))
        self.assertFalse(any("logout" in item for item in plan["lessons"]))
        self.assertFalse(any("password" in item for item in plan["lessons"]))
        self.assertEqual(plan["materials"][0]["name"], "Конспект")
        self.assertNotIn("secret-token", plan["materials"][0]["name"])
        self.assertNotIn("abcdef", plan["materials"][0]["name"])

    def test_cluster_when_links_do_not_say_lesson(self):
        plan = classify(
            "https://school.example/program",
            [
                {"href": "/course/item/1", "text": "Один"},
                {"href": "/course/item/2", "text": "Два"},
                {"href": "/course/item/3", "text": "Три"},
                {"href": "/about", "text": "О школе"},
            ],
        )
        self.assertEqual(
            plan["lessons"],
            [
                "https://school.example/course/item/1",
                "https://school.example/course/item/2",
                "https://school.example/course/item/3",
            ],
        )

    def test_next_link_and_plain_filename(self):
        plan = classify(
            "https://school.example/lesson/1",
            [
                {"href": "https://school.example/lesson/2", "text": "Следующий"},
                {"href": "https://school.example/files/note.txt", "text": "скачать", "download": True},
            ],
        )
        self.assertEqual(plan["next"], "https://school.example/lesson/2")
        self.assertEqual(plan["lessons"], [])
        self.assertEqual(material_name("https://school.example/files/note.txt", "скачать"), "note.txt")

    def test_saved_course_is_searchable_without_urls(self):
        home = tempfile.mkdtemp(prefix="uchenik-course-")
        os.environ["UCHENIK_HOME"] = home
        db = connect()
        result = import_course(
            db,
            [
                {
                    "title": "Урок 1",
                    "text": "Порог семнадцать относится к демонстрации курса.",
                    "materials": [
                        {"name": "Конспект.txt", "data": "Заметка порога для поиска.".encode(), "text": "Заметка порога для поиска."},
                        {"name": "Слайд.pdf", "data": PDF, "text": None},
                    ],
                }
            ],
        )
        self.assertEqual(result["lessons"], 1)
        self.assertEqual(result["files"], 2)
        self.assertNotIn("http", result["summary"])
        self.assertIn("порог", search(db, "порог семнадцать")[0]["snippet"].casefold())
        self.assertTrue(search(db, "заметка порога"))
        self.assertIn("Урок 1", [item["title"] for item in list_documents(db)])
        slide = search(db, "Слайд")
        self.assertTrue(slide)
        self.assertIn("не извлекался", slide[0]["snippet"])
        stored = list(Path(home, "materials").iterdir())
        self.assertEqual(len(stored), 2)
        db.close()


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class CourseWindowTests(unittest.TestCase):
    def test_installed_browser_reads_lessons_and_files(self):
        if os.environ.get("UCHENIK_SKIP_LIVE_BROWSER") == "1":
            self.skipTest("в сборке живой браузер не запускаем: на macOS он вызывает запрос локальной сети от системного Python")
        browser = find_browser()
        if browser is None:
            self.skipTest("Chrome или Edge не установлены")
        home = tempfile.mkdtemp(prefix="uchenik-course-live-")
        os.environ["UCHENIK_HOME"] = home
        http_port = _free_port()
        debug_port = _free_port()
        server = ThreadingHTTPServer(("127.0.0.1", http_port), Fixture)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        profile = tempfile.mkdtemp(prefix="uchenik-browser-")
        command = [
            browser[0],
            f"--remote-debugging-port={debug_port}",
            "--remote-debugging-address=127.0.0.1",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile}",
            "--headless=new",
            "--no-first-run",
            "--disable-gpu",
            f"http://127.0.0.1:{http_port}/program",
        ]
        if os.name != "nt" and os.uname().sysname != "Darwin":
            command.insert(-1, "--no-sandbox")
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            found = None
            for _ in range(40):
                time.sleep(0.25)
                try:
                    found = read_course(debug_port)
                except Exception:
                    found = None
                if found and found.get("status") == "completed":
                    break
                found = None
            self.assertIsNotNone(found, "окно браузера не открыло программу курса")
            db = connect()
            imported = import_course(db, found["pages"], note=found.get("note") or "")
            self.assertGreaterEqual(imported["lessons"], 2)
            self.assertGreaterEqual(imported["files"], 2)
            blob = " ".join(row["body"] for row in db.execute("SELECT body FROM documents"))
            self.assertIn("Порог семнадцать", blob)
            self.assertIn("Лазурь", blob)
            self.assertIn("Заметка порога", blob)
            self.assertNotIn("secret-pass", blob)
            self.assertNotIn("secret-token", blob)
            self.assertNotIn("evil.example", blob)
            self.assertTrue((Path(home) / "materials").is_dir())
            db.close()
        finally:
            process.kill()
            server.shutdown()
            shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
