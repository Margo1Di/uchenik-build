from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("UCHENIK_HOME", tempfile.mkdtemp(prefix="uchenik-connect-"))

from uchenik.connect import cli_sees, connect_app, connect_vscode_bundle, list_apps, snippet, undo_app  # noqa: E402


def _extensions(home: Path) -> None:
    root = home / ".vscode" / "extensions"
    for name in ("anthropic.claude-code-9", "openai.chatgpt-9", "moonshot-ai.kimi-code-9"):
        (root / name).mkdir(parents=True, exist_ok=True)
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

    def test_vscode_button_keeps_other_servers_and_writes_skill(self):
        folder = self.home / "Library" / "Application Support" / "Code" / "User"
        folder.mkdir(parents=True)
        _extensions(self.home)
        config = folder / "mcp.json"
        config.write_text(json.dumps({"servers": {"other": {"command": "keep"}}}), encoding="utf-8")
        claude = self.home / ".claude.json"
        claude.write_text(json.dumps({"mcpServers": {"foreign": {"command": "stay"}}}), encoding="utf-8")
        agents = self.home / "AGENTS.md"
        agents.write_text("# Своё\n", encoding="utf-8")
        result = connect_vscode_bundle(self.home, "Darwin")
        self.assertEqual(result["status"], "completed")
        saved = json.loads(config.read_text(encoding="utf-8"))
        self.assertEqual(saved["servers"]["other"]["command"], "keep")
        self.assertIn("uchenik", saved["servers"])
        claude_saved = json.loads(claude.read_text(encoding="utf-8"))
        self.assertEqual(claude_saved["mcpServers"]["foreign"]["command"], "stay")
        self.assertIn("uchenik", claude_saved["mcpServers"])
        self.assertTrue((self.home / ".claude" / "skills" / "uchenik" / "SKILL.md").is_file())
        text = agents.read_text(encoding="utf-8")
        self.assertIn("# Своё", text)
        self.assertIn("Ученик, пройди курс", text)
        self.assertNotIn("0.0.0.0", result["summary"])
        self.assertIn("Перезапусти VS Code", result["summary"])
        toml = (self.home / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertIn("[mcp_servers.uchenik]", toml)
        kimi = json.loads((self.home / ".kimi-code" / "mcp.json").read_text(encoding="utf-8"))
        self.assertIn("uchenik", kimi["mcpServers"])
        agent = (self.home / ".claude" / "agents" / "uchenik.md").read_text(encoding="utf-8")
        self.assertIn("name: uchenik", agent)
        self.assertIn("mcp__uchenik__", agent)

    def test_button_replaces_old_uchenik_path_and_keeps_other_json(self):
        folder = self.home / "Library" / "Application Support" / "Code"
        folder.mkdir(parents=True)
        _extensions(self.home)
        claude = self.home / ".claude.json"
        claude.write_text(
            json.dumps(
                {
                    "user": "keep-me",
                    "mcpServers": {
                        "foreign": {"command": "stay"},
                        "uchenik": {
                            "command": r"C:\Users\marga\AppData\Local\Ученик\uchenik-core.exe",
                            "args": ["mcp"],
                        },
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        codex = self.home / ".codex" / "config.toml"
        codex.parent.mkdir(parents=True)
        codex.write_text(
            "[keep]\ny = 1\n\n[mcp_servers.uchenik]\ncommand = \"C:\\\\Users\\\\marga\\\\AppData\\\\Local\\\\Ученик\\\\uchenik-core.exe\"\nargs = [\"mcp\"]\n\n[other]\nx = 2\n",
            encoding="utf-8",
        )
        result = connect_vscode_bundle(self.home, "Darwin")
        self.assertEqual(result["status"], "completed")
        saved = json.loads(claude.read_text(encoding="utf-8"))
        self.assertEqual(saved["user"], "keep-me")
        self.assertEqual(saved["mcpServers"]["foreign"]["command"], "stay")
        command = saved["mcpServers"]["uchenik"]["command"]
        self.assertNotIn("Ученик", command)
        self.assertTrue((self.home / ".claude" / "skills" / "uchenik" / "SKILL.md").is_file())
        toml = codex.read_text(encoding="utf-8")
        self.assertIn("[keep]", toml)
        self.assertIn("[other]", toml)
        self.assertEqual(toml.count("[mcp_servers.uchenik]"), 1)
        self.assertNotIn("Ученик", toml)
        self.assertIn("Перезапусти VS Code", result["summary"])

    def test_button_creates_claude_json_when_it_was_missing(self):
        folder = self.home / "Library" / "Application Support" / "Code"
        folder.mkdir(parents=True)
        _extensions(self.home)
        result = connect_vscode_bundle(self.home, "Darwin")
        saved = json.loads((self.home / ".claude.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["mcpServers"]["uchenik"]["args"][-1], "mcp")
        self.assertTrue((self.home / ".claude" / "skills" / "uchenik" / "SKILL.md").is_file())
        self.assertIn("[mcp_servers.uchenik]", (self.home / ".codex" / "config.toml").read_text(encoding="utf-8"))
        self.assertIn("Перезапусти VS Code", result["summary"])
        self.assertTrue((self.home / ".claude" / "agents" / "uchenik.md").is_file())
        seen = cli_sees(self.home, "claude")
        if seen is not None:
            self.assertTrue(seen)
        seen_codex = cli_sees(self.home, "codex")
        if seen_codex is not None:
            self.assertTrue(seen_codex)

    def test_duplicate_keys_survive_and_every_card_writes(self):
        raw = '{"C:/proj":{"a":1},"c:/proj":{"a":2},"mcpServers":{"foreign":{"command":"stay"}}}'
        ids = ["claude-code", "cursor", "claude-desktop", "windsurf", "lmstudio", "jan", "zed", "codex", "kimi", "vscode"]
        for app_id in ids:
            home = Path(tempfile.mkdtemp(prefix="uchenik-card-"))
            _extensions(home)
            (home / "Library" / "Application Support" / "Code").mkdir(parents=True)
            (home / ".claude").mkdir()
            (home / ".codex").mkdir()
            (home / ".kimi-code").mkdir()
            (home / ".cursor").mkdir()
            (home / ".lmstudio").mkdir()
            (home / ".codeium" / "windsurf").mkdir(parents=True)
            (home / "Library" / "Application Support" / "Claude").mkdir(parents=True)
            (home / "Library" / "Application Support" / "Jan").mkdir(parents=True)
            (home / ".config" / "zed").mkdir(parents=True)
            if app_id == "claude-code":
                (home / ".claude.json").write_text(raw, encoding="utf-8")
            result = connect_app(app_id, home, "Darwin")
            self.assertEqual(result["status"], "completed", app_id)
            self.assertIn("Перезапусти", result["summary"])
        home = Path(tempfile.mkdtemp(prefix="uchenik-dup-"))
        _extensions(home)
        (home / "Library" / "Application Support" / "Code").mkdir(parents=True)
        (home / ".claude.json").write_text(raw, encoding="utf-8")
        connect_vscode_bundle(home, "Darwin")
        text = (home / ".claude.json").read_text(encoding="utf-8")
        self.assertIn("C:/proj", text)
        self.assertIn("c:/proj", text)
        self.assertIn("foreign", text)
        self.assertIn("uchenik", text)
        for app_id in ("chatgpt", "cherry"):
            result = connect_app(app_id, home, "Darwin")
            self.assertEqual(result["status"], "failed", app_id)
            self.assertTrue(result["summary"])
            self.assertNotIn("0.0.0.0", result["summary"])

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
