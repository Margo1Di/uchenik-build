"""Доработки ядра после #8: хранилище, подпись, сниппет, аренда, автозапуск."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-state2-")
os.environ["UCHENIK_VAULT"] = "memory"

from uchenik.autostart import apply_autostart, enabled  # noqa: E402
from uchenik.connect import snippet  # noqa: E402
from uchenik.lifecycle import claim_lease, recover_tasks  # noqa: E402
from uchenik.os_vault import choose_backend  # noqa: E402
from uchenik.store import add_document, connect, new_task  # noqa: E402
from uchenik.update_verify import load_public_key, verify_minisign  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class CoreStateTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="uchenik-state2-case-")
        os.environ["UCHENIK_HOME"] = self.home
        os.environ["UCHENIK_VAULT"] = "memory"
        self.auto = tempfile.mkdtemp(prefix="uchenik-auto-")
        os.environ["UCHENIK_AUTOSTART_DIR"] = self.auto

    def test_memory_vault_needs_an_explicit_flag(self):
        self.assertIn("unittest", sys.modules)
        self.assertEqual(choose_backend("win32", False, {}), "os")
        self.assertEqual(choose_backend("darwin", False, {"UCHENIK_VAULT": "memory"}), "memory")
        self.assertEqual(choose_backend("win32", True, {"UCHENIK_VAULT": "memory"}), "os")
        self.assertEqual(choose_backend("linux", False, {}), "memory")
        source = (ROOT / "core" / "uchenik" / "os_vault.py").read_text(encoding="utf-8")
        self.assertNotIn("sys.modules", source)

    def test_shipped_public_key_matches_the_minisign_fixture(self):
        public = load_public_key()
        self.assertIn("minisign public key", public)
        self.assertNotIn("BEGIN", public)
        folder = ROOT / "core" / "tests" / "fixtures" / "minisign"
        message = (folder / "SHA256SUMS").read_bytes().replace(b"\r\n", b"\n")
        signature = (folder / "SHA256SUMS.sig").read_text(encoding="utf-8")
        self.assertEqual(verify_minisign(message, signature, public), "ok")
        self.assertEqual(verify_minisign(message + b"x", signature, public), "bad")

    def test_http_snippet_names_the_header_and_hides_the_secret(self):
        (Path(self.home) / "runtime").mkdir()
        (Path(self.home) / "runtime" / "instance.json").write_text(
            json.dumps({"port": 9123, "pid": 1}),
            encoding="utf-8",
        )
        (Path(self.home) / "runtime" / "human.token").write_text("secret-token-value", encoding="utf-8")
        found = snippet()
        self.assertIn("127.0.0.1:9123/mcp", found["http"])
        self.assertIn("Authorization: Bearer", found["note"])
        self.assertNotIn("secret-token-value", json.dumps(found))
        self.assertNotIn("0.0.0.0", found["http"])

    def test_restart_does_not_repeat_a_checkpoint_and_records_a_gap(self):
        db = connect()
        task_id = new_task(db, "learn", "идёт")
        add_document(db, "урок.md", "урок", "порог семнадцать")
        db.execute("UPDATE tasks SET detail=? WHERE id=?", (f"checkpoint:{task_id}", task_id))
        db.commit()
        other = new_task(db, "learn", "оборвалось")
        first = recover_tasks(db)
        self.assertEqual(first["finished"], [task_id])
        self.assertEqual(first["requeued"], [other])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()[0], "completed")
        self.assertFalse(claim_lease(db, other, "второй", 30) and claim_lease(db, other, "третий", 30))
        gaps = db.execute("SELECT COUNT(*) FROM schema_events WHERE kind='capture.gap'").fetchone()[0]
        self.assertEqual(gaps, 1)
        again = recover_tasks(db)
        self.assertEqual(again["finished"], [])
        self.assertEqual(again["requeued"], [])
        db.close()

    def test_autostart_is_off_until_asked_and_can_be_removed(self):
        self.assertFalse(enabled())
        turned = apply_autostart(True)
        self.assertTrue(turned["autostart"])
        self.assertTrue(enabled())
        marker = next(Path(self.auto).iterdir())
        self.assertIn("uchenik", marker.read_text(encoding="utf-8").lower())
        stopped = apply_autostart(False)
        self.assertFalse(stopped["autostart"])
        self.assertFalse(enabled())

    def test_checksum_signer_does_not_print_the_secret(self):
        folder = Path(tempfile.mkdtemp(prefix="uchenik-sums-"))
        (folder / "Uchenik.exe").write_bytes(b"installer")
        bindir = Path(tempfile.mkdtemp(prefix="uchenik-fake-minisign-"))
        if sys.platform == "win32":
            fake = bindir / "minisign.cmd"
            fake.write_text(
                "\r\n".join(
                    [
                        "@echo off",
                        "setlocal enabledelayedexpansion",
                        "set prev=",
                        ":loop",
                        "if \"%~1\"==\"\" goto write",
                        "if \"!prev!\"==\"-x\" set out=%~1",
                        "set prev=%~1",
                        "shift",
                        "goto loop",
                        ":write",
                        ">\"%out%\" echo signed",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
        else:
            fake = bindir / "minisign"
            fake.write_text(
                textwrap.dedent(
                    """\
                    #!/bin/sh
                    out=""
                    prev=""
                    for arg in "$@"; do
                      if [ "$prev" = "-x" ]; then out="$arg"; fi
                      prev="$arg"
                    done
                    printf 'signed\\n' > "$out"
                    """
                ),
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        env = os.environ.copy()
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        env["UPDATE_SIGNING_KEY"] = "super-secret-update-key-file"
        done = subprocess.run(
            [sys.executable, str(ROOT / "probes" / "sign-checksums.py"), str(folder)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("super-secret-update-key-file", done.stdout + done.stderr)
        self.assertTrue((folder / "SHA256SUMS").is_file())
        self.assertTrue((folder / "SHA256SUMS.sig").is_file())
        workflow = (ROOT / ".github" / "workflows" / "core-installer.yml").read_text(encoding="utf-8")
        self.assertIn("UPDATE_SIGNING_KEY", workflow)
        self.assertNotIn("super-secret-update-key-file", workflow)
        states = (ROOT / "docs" / "contracts" / "states.md").read_text(encoding="utf-8")
        self.assertIn("capture.gap", states)
        self.assertIn("integrity_check", states)

    def test_profile_stays_under_the_idle_goal(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "core")
        env["UCHENIK_HOME"] = self.home
        done = subprocess.run([sys.executable, "-m", "uchenik", "--profile"], capture_output=True, text=True, env=env, cwd=str(ROOT), check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        report = json.loads(done.stdout)
        self.assertLessEqual(report["idle_rss_mib"], 450)
        self.assertEqual(report["paid_calls"], 0)
        self.assertLessEqual(report["startup_seconds"], 10)


if __name__ == "__main__":
    unittest.main()
