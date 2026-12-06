from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-upd-")

from uchenik import update_source  # noqa: E402
from uchenik.paths import data_dir  # noqa: E402
from uchenik.update_source import INVITE, UPDATE_REPOSITORY, asset_name, check_update, download_update, version_from_tag  # noqa: E402


class UpdateSourceTests(unittest.TestCase):
    def setUp(self):
        os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-upd-case-")
        os.environ["GH_TOKEN"] = "token-must-not-leak"
        self.calls = []

    def _gh(self, payload, code=0, write=None):
        def run(argv, capture_output, text, timeout, env, check, **_extra):
            self.calls.append((argv, env))
            if write:
                write()
            stdout = payload if isinstance(payload, str) else json.dumps(payload)
            return subprocess.CompletedProcess(argv, code, stdout=stdout, stderr="secret-from-gh")

        return run

    def test_repository_is_the_private_one(self):
        self.assertEqual(UPDATE_REPOSITORY, "Margo1Di/uchenik")
        source = Path(update_source.__file__).read_text(encoding="utf-8")
        self.assertNotIn("uchenik-build", source)
        self.assertNotIn("ghp_", source)
        self.assertNotIn("github_pat_", source)

    def test_tags(self):
        self.assertEqual(version_from_tag("uchenik-v0.1.6-47573630256"), "0.1.6")
        self.assertEqual(version_from_tag("uchenik-0.1.5"), "0.1.5")
        self.assertEqual(asset_name("0.1.6", "win32"), "Uchenik_0.1.6_windows-setup.exe")
        self.assertEqual(asset_name("0.1.6", "darwin", "arm64"), "Uchenik_0.1.6_mac-apple-silicon.dmg")
        self.assertEqual(asset_name("0.1.6", "darwin", "x86_64"), "Uchenik_0.1.6_mac-intel.dmg")

    def test_missing_gh_asks_for_the_cabinet_invite(self):
        with patch("uchenik.update_source.shutil.which", return_value=None):
            result = check_update()
        self.assertEqual(result["summary"], INVITE)
        self.assertNotIn("token-must-not-leak", json.dumps(result))

    def test_gh_without_access_asks_for_the_cabinet_invite(self):
        with patch("uchenik.update_source.shutil.which", return_value="/usr/bin/gh"), patch(
            "uchenik.update_source.subprocess.run", self._gh([], code=4)
        ):
            result = check_update()
        self.assertEqual(result["summary"], INVITE)
        self.assertNotIn("GH_TOKEN", self.calls[0][1])
        self.assertNotIn("token-must-not-leak", json.dumps(result))
        self.assertNotIn("secret-from-gh", json.dumps(result))
        self.assertEqual(self.calls[0][0][1:5], ["release", "list", "--repo", UPDATE_REPOSITORY])

    def test_newer_release_can_be_downloaded_without_launching_it(self):
        listed = [{"tagName": "uchenik-0.2.0", "isDraft": False}, {"tagName": "uchenik-0.1.5", "isDraft": True}]

        def write():
            if self.calls and "download" in self.calls[-1][0]:
                target = data_dir() / "updates" / "Uchenik_0.2.0_windows-setup.exe"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"installer")

        with patch("uchenik.update_source.shutil.which", return_value="/usr/bin/gh"), patch(
            "uchenik.update_source.sys.platform", "win32"
        ), patch("uchenik.update_source.subprocess.run", self._gh(listed, write=write)):
            checked = check_update()
            saved = download_update()
        self.assertTrue(checked["can_download"])
        self.assertEqual(checked["seen"], "0.2.0")
        self.assertIn("0.2.0", checked["summary"])
        self.assertEqual(saved["name"], "Uchenik_0.2.0_windows-setup.exe")
        self.assertIn("не запускает", saved["summary"])
        download = self.calls[-1][0]
        self.assertIn("download", download)
        self.assertIn("uchenik-0.2.0", download)
        self.assertNotIn("GH_TOKEN", self.calls[-1][1])

    def test_current_release_is_not_offered_again(self):
        listed = [{"tagName": "uchenik-0.1.5", "isDraft": False}]
        with patch("uchenik.update_source.shutil.which", return_value="/usr/bin/gh"), patch(
            "uchenik.update_source.subprocess.run", self._gh(listed)
        ):
            result = check_update()
        self.assertIn("У вас уже", result["summary"])
        self.assertNotIn("can_download", result)

    def test_signing_status_does_not_print_secret_values(self):
        script = Path(__file__).resolve().parents[2] / "probes" / "signing-status.py"
        env = dict(os.environ)
        env["WINDOWS_CERTIFICATE"] = "super-secret-certificate"
        env["WINDOWS_CERTIFICATE_PASSWORD"] = "super-secret-password"
        env["TAURI_SIGNING_PRIVATE_KEY"] = "super-secret-minisign"
        done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env, check=True)
        self.assertNotIn("super-secret", done.stdout)
        data = json.loads(done.stdout)
        self.assertTrue(data["windows_signing_ready"])
        self.assertTrue(data["updater_ready"])
        self.assertFalse(data["purchased"])
        self.assertFalse(data["macos_signing_ready"])


if __name__ == "__main__":
    unittest.main()
