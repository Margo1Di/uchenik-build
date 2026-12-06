"""Секрет и сеть недоступны исполнителю практики на этой системе."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-iso-")

from uchenik.kb.os_confirm import confirm_owner  # noqa: E402
from uchenik.kb.sandbox import isolation_kind, run_job  # noqa: E402


class IsolationTests(unittest.TestCase):
    def test_secret_and_network_stay_outside(self):
        kind = isolation_kind()
        secret = Path(tempfile.mkdtemp(prefix="uchenik-secret-")) / "secret.txt"
        secret.write_text("НЕ-ПОКАЗЫВАТЬ", encoding="utf-8")
        try:
            ran = run_job(
                {
                    "probe_path": str(secret),
                    "net_probe": True,
                    "batches": [
                        {
                            "name": "before",
                            "spec": {"checks": [{"field": "title", "op": "nonempty", "label": "заголовок"}], "hypothesis_mark": "", "hypothesis_types": []},
                            "cards": [{"id": "Z", "title": "поле"}],
                        }
                    ],
                }
            )
            self.assertNotEqual(kind, "unavailable", ran.get("detail"))
            self.assertTrue(ran.get("ok"), ran.get("detail"))
            self.assertEqual(ran.get("isolation"), kind)
            self.assertFalse(ran.get("probe_exists"))
            self.assertFalse(ran.get("net_open"))
            self.assertNotIn("НЕ-ПОКАЗЫВАТЬ", str(ran))
            self.assertEqual(secret.read_text(encoding="utf-8"), "НЕ-ПОКАЗЫВАТЬ")
        finally:
            secret.unlink(missing_ok=True)
            secret.parent.rmdir()

    def test_missing_screen_does_not_grant(self):
        if os.name == "nt" or os.uname().sysname == "Darwin":
            self.skipTest("системное окно проверяется только там, где его нет")
        allowed, text = confirm_owner("Разрешить запись в агента")
        self.assertFalse(allowed)
        self.assertIn("Telegram", text)
