"""Трасса MCP: в каждом клиенте вызов uchenik_status, у Claude и Codex ещё mcp list.

Платных моделей нет. Клиент здесь — его штатный файл и та команда, которую он сам запустит.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from uchenik.connect import (  # noqa: E402
    _config,
    _jan_config,
    _local,
    _one,
    _support,
    _windsurf_configs,
    _zed_settings,
    handle_request,
)

# Штатный файл, куда клиент смотрит сам. Относительно домашнего каталога.
_OFFICIAL = {
    "Windows": {
        "vscode": "AppData/Roaming/Code/User/mcp.json",
        "claude-code": ".claude.json",
        "codex": ".codex/config.toml",
        "kimi": ".kimi-code/mcp.json",
        "cursor": ".cursor/mcp.json",
        "claude-desktop": "AppData/Roaming/Claude/claude_desktop_config.json",
        "chatgpt": ".codex/config.toml",
        "windsurf": ".codeium/windsurf/mcp_config.json",
        "lmstudio": ".lmstudio/mcp.json",
        "jan": "AppData/Roaming/Jan/data/mcp_config.json",
        "zed": "AppData/Roaming/Zed/settings.json",
    },
    "Darwin": {
        "vscode": "Library/Application Support/Code/User/mcp.json",
        "claude-code": ".claude.json",
        "codex": ".codex/config.toml",
        "kimi": ".kimi-code/mcp.json",
        "cursor": ".cursor/mcp.json",
        "claude-desktop": "Library/Application Support/Claude/claude_desktop_config.json",
        "chatgpt": ".codex/config.toml",
        "windsurf": ".codeium/windsurf/mcp_config.json",
        "lmstudio": ".lmstudio/mcp.json",
        "jan": "Library/Application Support/Jan/data/mcp_config.json",
        "zed": ".config/zed/settings.json",
    },
    "Linux": {
        "vscode": ".config/Code/User/mcp.json",
        "claude-code": ".claude.json",
        "codex": ".codex/config.toml",
        "kimi": ".kimi-code/mcp.json",
        "cursor": ".cursor/mcp.json",
        "claude-desktop": ".config/Claude/claude_desktop_config.json",
        "chatgpt": ".codex/config.toml",
        "windsurf": ".codeium/windsurf/mcp_config.json",
        "lmstudio": ".lmstudio/mcp.json",
        "jan": ".local/share/Jan/data/mcp_config.json",
        "zed": ".config/zed/settings.json",
    },
}

CLIENTS = (
    "vscode",
    "claude-code",
    "codex",
    "kimi",
    "cursor",
    "claude-desktop",
    "chatgpt",
    "windsurf",
    "lmstudio",
    "jan",
    "zed",
    "cherry",
)


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="uchenik-clients-"))
    system = "Windows" if os.name == "nt" else ("Darwin" if sys.platform == "darwin" else "Linux")
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    os.environ["UCHENIK_HOME"] = str(home / "data")
    os.environ["UCHENIK_SKIP_OPEN"] = "1"
    if system == "Windows":
        os.environ["APPDATA"] = str(home / "AppData" / "Roaming")
        os.environ["LOCALAPPDATA"] = str(home / "AppData" / "Local")
    _plant(home, system)
    for app_id in CLIENTS:
        prepared = handle_request({"id": app_id}, home, system)
        if prepared.get("status") != "needs_confirm":
            print("PREPARE_FAIL", app_id, prepared.get("summary"))
            return 1
        result = handle_request({"id": app_id, "confirm": prepared["preview_id"]}, home, system)
        if result.get("status") != "completed":
            print("CONFIRM_FAIL", app_id, result.get("summary"))
            return 1
        if not _official_written(app_id, home, system):
            return 1
    port = _free_port()
    core = _start_core(home, port)
    try:
        if not _wait(core, port):
            print("CORE_DOWN")
            return 1
        for app_id in CLIENTS:
            command, extra = _client_command(app_id, home, system)
            if not command:
                print("NO_COMMAND", app_id)
                return 1
            status = _call_status(command, extra, home)
            if status.get("core") != "running" or not status.get("version"):
                print("STATUS_FAIL", app_id, status)
                return 1
            print("TRACE", app_id, system, "uchenik_status", status.get("version"))
        command, extra = _client_command("vscode", home, system)
        submitted = _call_tool(command, extra, home, "uchenik_submit_task", {"intent": "один и тот же агент"})
        task_id = str(submitted.get("task_id") or "")
        if not task_id or submitted.get("status") != "queued":
            print("SUBMIT_FAIL", submitted)
            return 1
        for app_id in CLIENTS:
            command, extra = _client_command(app_id, home, system)
            seen = _call_tool(command, extra, home, "uchenik_task_status", {"task_id": task_id})
            if seen.get("task_id") != task_id:
                print("TASK_MISMATCH", app_id, seen)
                return 1
            print("TRACE", app_id, system, "same_task", task_id)
        if not _cabinet_sees(port, task_id):
            return 1
        command, extra = _client_command("claude-code", home, system)
        continued = _call_tool(command, extra, home, "uchenik_telegram", {"phrase": "продолжи " + task_id})
        if continued.get("task_id") != task_id:
            print("TG_FAIL", continued)
            return 1
        print("TRACE", "telegram", system, "same_task", task_id)
        if _lesson(home, system) != 0:
            return 1
        if _lists(home) != 0:
            return 1
    finally:
        _stop(core)
    print("CLIENTS_OK", system)
    return 0


def _plant(home: Path, system: str) -> None:
    support = _support(home, system)
    local = _local(home, system)
    folders = [
        support / "Code",
        home / ".claude",
        home / ".codex",
        home / ".kimi-code",
        home / ".cursor",
        support / "Claude",
        local / "Programs" / "ChatGPT",
        home / ".codeium" / "windsurf",
        home / ".lmstudio",
        _jan_config(home, system).parents[1],
        _zed_settings(home, system).parent,
        support / "Cherry Studio",
        _config(home, system) / "zed",
    ]
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)


def _client_command(app_id: str, home: Path, system: str) -> tuple[list[str], dict]:
    if app_id == "cherry":
        from uchenik.connect import core_launch

        launch = core_launch()
        return [launch["command"], *launch["args"]], dict(launch.get("env") or {})
    spec = _one(app_id, home, system)
    path = spec["config"]
    marker = spec["marker"]
    text = path.read_text(encoding="utf-8")
    if marker[0] == "toml":
        command = ""
        args: list[str] = []
        for line in text.splitlines():
            if line.startswith("command = "):
                command = json.loads(line.split("=", 1)[1].strip())
            if line.startswith("args = "):
                args = json.loads(line.split("=", 1)[1].strip())
        return [command, *args], {}
    data = json.loads(text)
    entry = data[marker[0]]["uchenik"]
    command = entry["command"]
    if isinstance(command, dict):
        command = command.get("path") or command.get("command")
    return [str(command), *[str(item) for item in entry.get("args") or []]], dict(entry.get("env") or {})


def _cabinet_sees(port: int, task_id: str) -> bool:
    import urllib.request

    token = (Path(tempfile.gettempdir()) / "uchenik-token.txt").read_text(encoding="utf-8").strip()
    request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/activity")
    request.add_header("Host", "127.0.0.1")
    request.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(request, timeout=5) as response:
        body = json.loads(response.read().decode("utf-8"))
    found = [item.get("id") for item in body.get("tasks") or []]
    if task_id not in found:
        print("CABINET_FAIL", task_id)
        return False
    print("TRACE", "cabinet", "same_task", task_id)
    return True


def _lesson(home: Path, system: str) -> int:
    command, extra = _client_command("vscode", home, system)
    status = _call_tool(command, extra, home, "uchenik_status", {})
    if status.get("core") != "running":
        print("LESSON_FAIL", "status", status)
        return 1
    created = _call_tool(command, extra, home, "uchenik_submit_task", {"intent": "первый урок"})
    if not created.get("task_id") or created.get("status") != "queued":
        print("LESSON_FAIL", "task", created)
        return 1
    catalog = _call_tool(command, extra, home, "uchenik_course_catalog", {})
    if "lessons" not in catalog or catalog.get("model_called"):
        print("LESSON_FAIL", "catalog", catalog)
        return 1
    print("LESSON", system, "1", "status", status.get("version"))
    print("LESSON", system, "2", "task", created["task_id"])
    print("LESSON", system, "3", "catalog", len(catalog.get("lessons") or []))
    return 0


def _official_written(app_id: str, home: Path, system: str) -> bool:
    if app_id == "cherry":
        return True
    table = _OFFICIAL.get(system) or _OFFICIAL["Linux"]
    relative = table[app_id]
    want = home.joinpath(*relative.split("/"))
    spec = _one(app_id, home, system)
    if spec["config"].resolve() != want.resolve() or not want.is_file():
        print("PATH_FAIL", app_id, spec["config"], want)
        return False
    if app_id == "windsurf":
        for path in _windsurf_configs(home, system):
            if not path.is_file():
                print("PATH_FAIL", "windsurf", path)
                return False
    return True


def _call_status(command: list[str], extra: dict, home: Path) -> dict:
    return _call_tool(command, extra, home, "uchenik_status", {})


def _call_tool(command: list[str], extra: dict, home: Path, name: str, arguments: dict) -> dict:
    env = os.environ.copy()
    env.update({str(key): str(value) for key, value in extra.items()})
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(_line({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}))
        proc.stdin.write(_line({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}))
        proc.stdin.flush()
        _read(proc.stdout)
        found = _read(proc.stdout)
        return json.loads(found["result"]["content"][0]["text"])
    finally:
        if proc.stdin:
            proc.stdin.close()
        if proc.stdout:
            proc.stdout.close()
        proc.kill()
        proc.wait(timeout=5)


def _lists(home: Path) -> int:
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
        done = subprocess.run([exe, "mcp", "list"], cwd=str(home), env=env, text=True, capture_output=True, timeout=40, check=False)
        text = (done.stdout or "") + (done.stderr or "")
        print(program.upper() + "_MCP_LIST")
        print(text[-800:])
        if "uchenik" not in text.lower():
            print("CLI_NO_UCHENIK", program)
            return 1
    return 0


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def _start_core(home: Path, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["UCHENIK_HOME"] = str(home / "data")
    env["UCHENIK_PORT"] = str(port)
    parts = [str(ROOT / "core")]
    for item in env.get("PYTHONPATH", "").split(os.pathsep):
        if item and item not in parts:
            parts.append(item)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["NO_PROXY"] = "*"
    return subprocess.Popen(
        [sys.executable, "-m", "uchenik"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _wait(proc: subprocess.Popen, port: int) -> bool:
    import time
    import urllib.request

    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.4) as response:
                body = json.loads(response.read().decode("utf-8"))
            if body.get("name") == "uchenik":
                return True
        except (OSError, json.JSONDecodeError):
            time.sleep(0.2)
    return False


def _stop(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    try:
        os.killpg(proc.pid, 15)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def _line(payload: dict) -> bytes:
    return json.dumps(payload).encode("utf-8") + b"\n"


def _read(stream) -> dict:
    line = stream.readline()
    if not line:
        raise OSError("closed")
    if line.lstrip().startswith(b"{"):
        return json.loads(line.decode("utf-8"))
    headers = {}
    current = line
    while current not in (b"\r\n", b"\n"):
        if b":" in current:
            name, value = current.split(b":", 1)
            headers[name.strip().lower()] = value.strip()
        current = stream.readline()
    length = int(headers.get(b"content-length") or b"0")
    return json.loads(stream.read(length).decode("utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
