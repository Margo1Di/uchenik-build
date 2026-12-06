"""MCP отвечает списком инструментов и поиском, без отдельного зависшего процесса."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

os.environ.setdefault("UCHENIK_HOME", tempfile.mkdtemp(prefix="uchenik-mcp-"))

from uchenik.mcp_http import handle  # noqa: E402


class McpToolsTests(unittest.TestCase):
    def test_list_and_search(self):
        tools = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [item["name"] for item in tools["result"]["tools"]]
        self.assertIn("поиск_в_знаниях", names)
        self.assertIn("уроки_каталога", names)
        found = handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "поиск_в_знаниях", "arguments": {"query": "урок"}},
            }
        )
        text = found["result"]["content"][0]["text"]
        self.assertIn("model_called", text)


if __name__ == "__main__":
    unittest.main()
