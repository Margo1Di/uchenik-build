"""Уроки Markdown и конспект вебинара без живого экрана и без нейросети."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-program-")

from uchenik.program import catalog, finish_webinar, mark_done  # noqa: E402
from uchenik.store import connect, list_documents  # noqa: E402


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="uchenik-program-case-"))
        os.environ["UCHENIK_HOME"] = str(self.home)

    def test_lessons_come_from_markdown_and_progress_is_saved(self):
        found = catalog()
        titles = [item["title"] for item in found["lessons"]]
        self.assertIn("Штирлиц", titles)
        self.assertIn("Связки нейросетей", titles)
        self.assertTrue(any(item["id"] == "telegram" for item in found["checks"]))
        updated = mark_done("01-shtirlits")
        done = next(item for item in updated["lessons"] if item["id"] == "01-shtirlits")
        self.assertTrue(done["done"])

    def test_webinar_note_lands_in_knowledge(self):
        db = connect()
        try:
            result = finish_webinar(db, "Спикер показал порог 17.")
            titles = [item["title"] for item in list_documents(db)]
        finally:
            db.close()
        self.assertTrue(result["saved"])
        self.assertIn("Конспект вебинара", titles)

    def test_unknown_lesson_is_refused(self):
        with self.assertRaises(ValueError):
            mark_done("нет-такого")
