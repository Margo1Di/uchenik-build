from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class LabelTests(unittest.TestCase):
    def test_back_and_plain_words(self):
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertGreaterEqual(html.count("← Назад"), 9)
        self.assertIn("Дальше", html)
        self.assertIn("Что было на прошлом уроке?", html)
        self.assertIn("Сохранит то, что сейчас на экране", html)
        self.assertIn("Отметит важный момент: кадр + слова этой минуты", html)
        self.assertIn("Спросит твою нейросеть про то, что сейчас на экране", html)
        self.assertIn("Резервная копия знаний", html)
        self.assertIn("Для опытных", html)
        self.assertIn("moonshot-ai.kimi-code-*", (ROOT / "program" / "08-kimi-code.md").read_text(encoding="utf-8"))
        conf = (ROOT / "src-tauri" / "windows" / "hooks.nsi").read_text(encoding="utf-8")
        self.assertIn("$LOCALAPPDATA\\Uchenik", conf)
        rust = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn('windows_subsystem = "windows"', rust)


if __name__ == "__main__":
    unittest.main()
