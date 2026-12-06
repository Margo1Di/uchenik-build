from __future__ import annotations

import os
import tempfile
import unittest

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-bak-")

from uchenik.backup import create_backup, list_backups, restore_backup  # noqa: E402
from uchenik.paths import data_dir  # noqa: E402
from uchenik.store import connect  # noqa: E402


class BackupTests(unittest.TestCase):
    def setUp(self):
        os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-bak-case-")

    def test_backup_roundtrip_does_not_copy_keys(self):
        db = connect()
        db.execute("CREATE TABLE IF NOT EXISTS marker(note TEXT)")
        db.execute("INSERT INTO marker(note) VALUES ('занятие-порог')")
        db.commit()
        db.close()
        key = data_dir() / "provider.key"
        key.write_text("secret-key", encoding="utf-8")
        frames = data_dir() / "captures"
        frames.mkdir()
        (frames / "urok-1.png").write_bytes(b"\x89PNG-frame")
        (frames / "telegram.api").write_text("not-a-frame", encoding="utf-8")
        made = create_backup()
        self.assertEqual(made["status"], "completed")
        self.assertEqual(made["integrity"], "ok")
        names = list_backups()["backups"]
        self.assertIn(made["name"], names)
        live = data_dir() / "uchenik.sqlite"
        live.write_bytes(b"replaced")
        (data_dir() / "captures" / "urok-1.png").unlink()
        restored = restore_backup(made["name"])
        self.assertEqual(restored["status"], "completed")
        self.assertFalse(restored["live_replaced"])
        self.assertEqual(live.read_bytes(), b"replaced")
        opened = __import__("sqlite3").connect(data_dir() / "instances" / restored["instance_id"] / "uchenik.sqlite")
        note = opened.execute("SELECT note FROM marker").fetchone()[0]
        opened.close()
        self.assertEqual(note, "занятие-порог")
        self.assertEqual((data_dir() / "instances" / restored["instance_id"] / "captures" / "urok-1.png").read_bytes(), b"\x89PNG-frame")
        self.assertFalse((data_dir() / "backups" / "provider.key").exists())
        copied = list((data_dir() / "backups").glob("uchenik-*-frames/*"))
        self.assertEqual([path.name for path in copied], ["urok-1.png"])
        self.assertNotIn(b"secret-key", (data_dir() / "backups" / made["name"].replace(".sqlite", ".manifest.json")).read_bytes())
        self.assertEqual(restore_backup("../provider.key")["status"], "failed")


if __name__ == "__main__":
    unittest.main()
