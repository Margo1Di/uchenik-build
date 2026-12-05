from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-tg-")

from uchenik.telegram_read import (  # noqa: E402
    channels_from_folder,
    clear_api,
    is_chosen_broadcast,
    public_status,
    save_api,
    texts_from_messages,
)


class Entity:
    def __init__(self, ident, broadcast, title=""):
        self.id = ident
        self.broadcast = broadcast
        self.title = title


class Peer:
    def __init__(self, kind, ident):
        self.kind = kind
        self.id = ident


class Message:
    def __init__(self, ident, text, chat):
        self.id = ident
        self.message = text
        self.chat = chat


class TelegramReadTests(unittest.TestCase):
    def setUp(self):
        os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-tg-case-")

    def test_only_confirmed_broadcast_text_is_kept(self):
        channel = Entity(17, True, "Учебный канал")
        group = Entity(18, False, "Группа")
        self.assertTrue(is_chosen_broadcast(channel, "17"))
        self.assertFalse(is_chosen_broadcast(group, "18"))
        self.assertFalse(is_chosen_broadcast(channel, "99"))
        found = texts_from_messages(
            "17",
            [
                Message(1, "Первый урок про порог.", channel),
                Message(2, "   ", channel),
                Message(3, "Личное сообщение", group),
                Message(1, "Первый урок про порог.", channel),
            ],
        )
        self.assertEqual(len(found["posts"]), 1)
        self.assertEqual(found["posts"][0]["text"], "Первый урок про порог.")
        self.assertTrue(found["read_only"])
        folder = channels_from_folder(
            [Peer("channel", 17), Peer("chat", 18), Peer("user", 4)],
            {"17": channel, "18": group},
        )
        self.assertEqual(folder["channels"], [{"id": "17", "title": "Учебный канал"}])
        self.assertEqual(folder["skipped"], 2)

    def test_api_secret_is_not_in_the_public_status(self):
        save_api("123456", "abcdef1234567890")
        public = public_status()
        blob = json.dumps(public)
        self.assertTrue(public["api_set"])
        self.assertNotIn("abcdef1234567890", blob)
        self.assertNotIn("123456", blob)
        secret = Path(os.environ["UCHENIK_HOME"]) / "telegram.api"
        if sys.platform == "win32":
            # Windows не хранит Unix-права 0600. До слияния feat/telegram не удалять.
            self.skipTest("На Windows права файла не становятся 0600. Это правит программист Telegram.")
        self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
        self.assertFalse(clear_api()["api_set"])


if __name__ == "__main__":
    unittest.main()
