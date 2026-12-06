"""Запись VS Code / Claude Code / Codex / Kimi и живой вывод mcp list."""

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

from uchenik.connect import connect_vscode_bundle, core_launch  # noqa: E402


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="uchenik-mcp-"))
    system = "Windows" if os.name == "nt" else "Linux"
    (home / ".vscode" / "extensions" / "anthropic.claude-code-1").mkdir(parents=True)
    (home / ".vscode" / "extensions" / "openai.chatgpt-1").mkdir(parents=True)
    (home / ".vscode" / "extensions" / "moonshot-ai.kimi-code-1").mkdir(parents=True)
    if system == "Windows":
        roaming = home / "AppData" / "Roaming"
        os.environ["APPDATA"] = str(roaming)
        os.environ["LOCALAPPDATA"] = str(home / "AppData" / "Local")
        (roaming / "Code").mkdir(parents=True)
    else:
        (home / ".config" / "Code").mkdir(parents=True)
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    result = connect_vscode_bundle(home, system)
    if result.get("status") != "completed":
        print("CONNECT_FAILED", result)
        return 1
    agent = (home / ".claude" / "agents" / "uchenik.md").read_text(encoding="utf-8")
    if "name: uchenik" not in agent:
        print("AGENT_MISSING")
        return 1
    kimi = json.loads((home / ".kimi-code" / "mcp.json").read_text(encoding="utf-8"))
    if "uchenik" not in kimi.get("mcpServers", {}):
        print("KIMI_MISSING")
        return 1
    codex = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
    if "[mcp_servers.uchenik]" not in codex:
        print("CODEX_MISSING")
        return 1
    if system == "Windows":
        vscode = roaming / "Code" / "User" / "mcp.json"
    else:
        vscode = home / ".config" / "Code" / "User" / "mcp.json"
    servers = json.loads(vscode.read_text(encoding="utf-8")).get("servers", {})
    if "uchenik" not in servers:
        print("COPILOT_MISSING")
        return 1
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
        if program == "codex":
            launch = core_launch()
            try:
                added = subprocess.run(
                    [exe, "mcp", "add", "uchenik", "--", launch["command"], *launch["args"]],
                    cwd=str(home),
                    env=env,
                    text=True,
                    capture_output=True,
                    timeout=40,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                print("CODEX_ADD_FAILED", exc.__class__.__name__)
                return 1
            print("CODEX_ADD", (added.stdout or "") + (added.stderr or ""))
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
