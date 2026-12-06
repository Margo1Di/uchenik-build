"""Запись VS Code / Claude Code / Codex / Kimi, ответ инструмента и вывод mcp list."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from uchenik.connect import handle_request  # noqa: E402


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="uchenik-mcp-"))
    if os.name == "nt":
        system = "Windows"
    elif sys.platform == "darwin":
        system = "Darwin"
    else:
        system = "Linux"
    (home / ".vscode" / "extensions" / "anthropic.claude-code-1").mkdir(parents=True)
    (home / ".vscode" / "extensions" / "openai.chatgpt-1").mkdir(parents=True)
    (home / ".vscode" / "extensions" / "moonshot-ai.kimi-code-1").mkdir(parents=True)
    if system == "Windows":
        roaming = home / "AppData" / "Roaming"
        os.environ["APPDATA"] = str(roaming)
        os.environ["LOCALAPPDATA"] = str(home / "AppData" / "Local")
        (roaming / "Code").mkdir(parents=True)
        vscode = roaming / "Code" / "User" / "mcp.json"
    elif system == "Darwin":
        (home / "Library" / "Application Support" / "Code").mkdir(parents=True)
        vscode = home / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
    else:
        (home / ".config" / "Code").mkdir(parents=True)
        vscode = home / ".config" / "Code" / "User" / "mcp.json"
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    os.environ["UCHENIK_HOME"] = str(home / "data")
    prepared = handle_request({"vscode": True}, home, system)
    if prepared.get("status") != "needs_confirm":
        print("PREPARE_FAILED", prepared)
        return 1
    if "SECRET" in prepared.get("preview", ""):
        print("PREVIEW_LEAK")
        return 1
    result = handle_request({"vscode": True, "confirm": prepared["preview_id"]}, home, system)
    if result.get("status") != "completed" or "Открой" not in result.get("summary", ""):
        print("CONNECT_FAILED", result)
        return 1
    for relative in ("AGENTS.md", ".claude/CLAUDE.md", ".codex/AGENTS.md", ".kimi-code/AGENTS.md"):
        if (home / relative).exists():
            print("GLOBAL_TOUCHED", relative)
            return 1
    agent = (home / ".claude" / "agents" / "uchenik.md").read_text(encoding="utf-8")
    if "name: uchenik" not in agent or "пройти_курс" in agent:
        print("AGENT_BAD")
        return 1
    kimi = json.loads((home / ".kimi-code" / "mcp.json").read_text(encoding="utf-8"))
    if "uchenik" not in kimi.get("mcpServers", {}):
        print("KIMI_MISSING")
        return 1
    codex = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
    if "[mcp_servers.uchenik]" not in codex:
        print("CODEX_MISSING")
        return 1
    servers = json.loads(vscode.read_text(encoding="utf-8")).get("servers", {})
    if "uchenik" not in servers or servers["uchenik"].get("type") != "stdio":
        print("COPILOT_MISSING")
        return 1
    bridge = subprocess.run([sys.executable, str(ROOT / "probes" / "check-mcp-bridge.py")], check=False)
    if bridge.returncode != 0:
        return bridge.returncode
    for program in ("claude", "codex"):
        exe = shutil.which(program) or shutil.which(program + ".cmd") or shutil.which(program + ".exe")
        if not exe:
            print("CLI_MISSING", program)
            return 1
        env = os.environ.copy()
        env["HOME"] = str(home)
        env["USERPROFILE"] = str(home)
        env["CODEX_HOME"] = str(home / ".codex")
        env["NO_PROXY"] = "*"
        try:
            done = subprocess.run(
                [exe, "mcp", "list"],
                cwd=str(home),
                env=env,
                text=True,
                capture_output=True,
                timeout=40,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            print("CLI_FAILED", program, exc.__class__.__name__)
            return 1
        text = (done.stdout or "") + (done.stderr or "")
        print(f"{program.upper()}_MCP_LIST")
        print(text)
        if "uchenik" not in text.lower():
            print("CLI_NO_UCHENIK", program)
            return 1
        print("CLI_OK", program)
    print("MCP_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
