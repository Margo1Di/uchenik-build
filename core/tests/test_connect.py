from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("UCHENIK_HOME", tempfile.mkdtemp(prefix="uchenik-connect-"))

from uchenik.connect import connect_app, list_apps, snippet, undo_app  # noqa: E402
from uchenik.mcp_http import handle  # noqa: E402


class ConnectTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="uchenik-home-"))
        os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-data-")

    def test_vscode_backup_and_undo_keep_other_servers(self):
        folder = self.home / "Library" / "Application Support" / "Code"
        folder.mkdir(parents=True)
        config = folder / "User" / "mcp.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"servers": {"other": {"command": "keep"}}}), encoding="utf-8")
        found = {item["id"]: item for item in list_apps(self.home, "Darwin")}
        self.assertTrue(found["vscode"]["installed"])
        self.assertFalse(found["chatgpt"]["can_write"])
        for item in found.values():
            self.assertNotIn("~/", item["plain"])
            self.assertNotIn("mcp.json", item["plain"])
            self.assertNotIn(".toml", item["plain"])
        self.assertIn("127.0.0.1", snippet()["http"])
        self.assertNotIn("0.0.0.0", snippet()["http"] + snippet()["stdio"])
        result = connect_app("vscode", self.home, "Darwin")
        self.assertEqual(result["status"], "completed")
        saved = json.loads(config.read_text(encoding="utf-8"))
        self.assertEqual(saved["servers"]["other"]["command"], "keep")
        self.assertIn("uchenik", saved["servers"])
        undone = undo_app("vscode", self.home, "Darwin")
        self.assertEqual(undone["status"], "completed")
        restored = json.loads(config.read_text(encoding="utf-8"))
        self.assertNotIn("uchenik", restored["servers"])
        self.assertEqual(restored["servers"]["other"]["command"], "keep")

    def test_http_mcp_searches_without_a_model(self):
        answer = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(answer["result"]["serverInfo"]["name"], "uchenik")
        tools = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [item["name"] for item in tools["result"]["tools"]]
        self.assertIn("uchenik_search", names)
        found = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "uchenik_search", "arguments": {"query": "порог"}}})
        self.assertIn("model_called", found["result"]["content"][0]["text"])
        self.assertNotIn("0.0.0.0", json.dumps(answer))


if __name__ == "__main__":
    unittest.main()
