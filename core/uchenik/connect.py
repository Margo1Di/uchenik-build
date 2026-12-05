"""Подключение одного и того же ядра к десктопным программам с MCP.

Пишем только известный файл настроек. Перед записью — копия. Отмена возвращает её.
Неизвестный формат не трогаем: человек копирует готовый фрагмент.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from uchenik.paths import data_dir

SNIPPET_NOTE = (
    "Это тот же Ученик и та же база на этом компьютере. "
    "Адрес только 127.0.0.1. Чужой сервер и 0.0.0.0 не используются."
)


def core_launch() -> dict:
    if getattr(sys, "frozen", False):
        return {"command": sys.executable, "args": ["mcp"], "env": {}}
    root = str(Path(__file__).resolve().parents[1])
    return {"command": sys.executable, "args": ["-m", "uchenik", "mcp"], "env": {"PYTHONPATH": root}}


def snippet() -> dict:
    launch = core_launch()
    stdio = {
        "mcpServers": {
            "uchenik": {
                "command": launch["command"],
                "args": launch["args"],
            }
        }
    }
    if launch["env"]:
        stdio["mcpServers"]["uchenik"]["env"] = launch["env"]
    http = {"mcpServers": {"uchenik": {"url": "http://127.0.0.1:8765/mcp"}}}
    return {
        "stdio": json.dumps(stdio, ensure_ascii=False, indent=2),
        "http": json.dumps(http, ensure_ascii=False, indent=2),
        "note": SNIPPET_NOTE,
    }


def list_apps(home: Path | None = None, system: str | None = None) -> list[dict]:
    home = home or Path.home()
    system = system or _system()
    found = []
    for spec in _specs(home, system):
        installed = _exists(spec["app"])
        config = spec["config"]
        connected = _connected(config, spec["marker"]) if config else False
        found.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "installed": installed,
                "connected": connected,
                "can_write": bool(spec.get("write")) and installed,
                "note": spec["plain"],
                "plain": spec["plain"],
                "detail": str(config) if config else "",
            }
        )
    return found


def connect_app(app_id: str, home: Path | None = None, system: str | None = None) -> dict:
    spec = _one(app_id, home, system)
    if spec is None:
        return {"status": "failed", "summary": "Такой программы в списке нет."}
    if not _exists(spec["app"]):
        return {"status": "failed", "summary": f"{spec['title']} на этом компьютере не найден."}
    if not spec.get("write"):
        return {"status": "failed", "summary": spec["plain"]}
    path = spec["config"]
    backup = _backup(app_id, path)
    try:
        spec["write"](path, core_launch())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        _restore_file(backup, path)
        return {"status": "failed", "summary": f"Не записал настройку {spec['title']}: {exc.__class__.__name__}."}
    _remember(app_id, backup, path)
    return {"status": "completed", "summary": f"{spec['title']} подключён. Прежняя настройка сохранена, её можно вернуть."}


def undo_app(app_id: str, home: Path | None = None, system: str | None = None) -> dict:
    spec = _one(app_id, home, system)
    if spec is None:
        return {"status": "failed", "summary": "Такой программы в списке нет."}
    state = _state()
    item = state.get(app_id)
    if not item:
        return {"status": "failed", "summary": "Возвращать нечего: Ученик ещё не менял этот файл."}
    path = Path(item["path"])
    backup = Path(item["backup"]) if item.get("backup") else None
    _restore_file(backup, path)
    state.pop(app_id, None)
    _write_state(state)
    return {"status": "completed", "summary": f"Настройка {spec['title']} возвращена."}


def _system() -> str:
    if sys.platform == "win32":
        return "Windows"
    if sys.platform == "darwin":
        return "Darwin"
    return "Linux"


def _exists(path: Path | None) -> bool:
    return bool(path and path.exists())


def _one(app_id: str, home: Path | None, system: str | None) -> dict | None:
    home = home or Path.home()
    system = system or _system()
    for spec in _specs(home, system):
        if spec["id"] == app_id:
            return spec
    return None


def _specs(home: Path, system: str) -> list[dict]:
    support = _support(home, system)
    local = _local(home, system)
    config = _config(home, system)
    return [
        {
            "id": "vscode",
            "title": "VS Code",
            "app": _first(
                support / "Code",
                local / "Programs" / "Microsoft VS Code",
                Path("/Applications/Visual Studio Code.app"),
            ),
            "config": support / "Code" / "User" / "mcp.json",
            "marker": ("servers", "uchenik"),
            "write": _write_vscode,
            "plain": "Ученик появится в VS Code и будет помнить те же занятия.",
        },
        {
            "id": "claude-code",
            "title": "Claude Code",
            "app": _first(home / ".claude", home / ".claude.json"),
            "config": home / ".claude.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в Claude Code и будет помнить те же занятия.",
        },
        {
            "id": "codex",
            "title": "Codex",
            "app": _first(home / ".codex"),
            "config": home / ".codex" / "config.toml",
            "marker": ("toml", "uchenik"),
            "write": _write_codex,
            "plain": "Ученик появится в Codex и будет помнить те же занятия.",
        },
        {
            "id": "kimi",
            "title": "Kimi Code",
            "app": _first(home / ".kimi"),
            "config": home / ".kimi" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в Kimi Code и будет помнить те же занятия.",
        },
        {
            "id": "cursor",
            "title": "Cursor",
            "app": _first(home / ".cursor", Path("/Applications/Cursor.app"), local / "Programs" / "cursor"),
            "config": home / ".cursor" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в Cursor и будет помнить те же занятия.",
        },
        {
            "id": "claude-desktop",
            "title": "Claude Desktop",
            "app": _first(support / "Claude", Path("/Applications/Claude.app")),
            "config": support / "Claude" / "claude_desktop_config.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в Claude и будет помнить те же занятия.",
        },
        {
            "id": "chatgpt",
            "title": "ChatGPT",
            "app": _first(Path("/Applications/ChatGPT.app"), local / "Programs" / "ChatGPT"),
            "config": None,
            "marker": None,
            "write": None,
            "plain": "Эту программу нельзя подключить одной кнопкой. Скопируйте настройку внизу страницы.",
        },
        {
            "id": "windsurf",
            "title": "Windsurf",
            "app": _first(home / ".codeium" / "windsurf", Path("/Applications/Windsurf.app")),
            "config": home / ".codeium" / "windsurf" / "mcp_config.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в Windsurf и будет помнить те же занятия.",
        },
        {
            "id": "lmstudio",
            "title": "LM Studio",
            "app": _first(home / ".lmstudio", support / "LM Studio", Path("/Applications/LM Studio.app")),
            "config": home / ".lmstudio" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "plain": "Ученик появится в LM Studio и будет помнить те же занятия.",
        },
        {
            "id": "cherry",
            "title": "Cherry Studio",
            "app": _first(support / "cherry-studio", Path("/Applications/Cherry Studio.app")),
            "config": None,
            "marker": None,
            "write": None,
            "plain": "Эту программу нельзя подключить одной кнопкой. Скопируйте настройку внизу страницы.",
        },
        {
            "id": "jan",
            "title": "Jan",
            "app": _first(home / ".jan", support / "Jan", Path("/Applications/Jan.app")),
            "config": None,
            "marker": None,
            "write": None,
            "plain": "Эту программу нельзя подключить одной кнопкой. Скопируйте настройку внизу страницы.",
        },
        {
            "id": "zed",
            "title": "Zed",
            "app": _first(config / "zed", Path("/Applications/Zed.app")),
            "config": config / "zed" / "settings.json",
            "marker": ("context_servers", "uchenik"),
            "write": _write_zed,
            "plain": "Ученик появится в Zed и будет помнить те же занятия.",
        },
    ]


def _support(home: Path, system: str) -> Path:
    if system == "Windows":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    if system == "Darwin":
        return home / "Library" / "Application Support"
    return home / ".config"


def _local(home: Path, system: str) -> Path:
    if system == "Windows":
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    if system == "Darwin":
        return home / "Library" / "Application Support"
    return home / ".local" / "share"


def _config(home: Path, system: str) -> Path:
    if system == "Windows":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    if system == "Darwin":
        return home / ".config"
    return home / ".config"


def _first(*paths: Path) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return paths[0] if paths else None


def _server_entry(launch: dict) -> dict:
    entry = {"command": launch["command"], "args": launch["args"]}
    if launch.get("env"):
        entry["env"] = launch["env"]
    return entry


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    found = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(found, dict):
        raise ValueError("json")
    return found


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_mcp_servers(path: Path, launch: dict) -> None:
    payload = _read_json(path)
    servers = payload.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
    servers["uchenik"] = _server_entry(launch)
    payload["mcpServers"] = servers
    _write_json(path, payload)


def _write_vscode(path: Path, launch: dict) -> None:
    payload = _read_json(path)
    servers = payload.get("servers")
    if not isinstance(servers, dict):
        servers = {}
    entry = {"type": "stdio", **_server_entry(launch)}
    servers["uchenik"] = entry
    payload["servers"] = servers
    _write_json(path, payload)


def _write_zed(path: Path, launch: dict) -> None:
    payload = _read_json(path)
    servers = payload.get("context_servers")
    if not isinstance(servers, dict):
        servers = {}
    servers["uchenik"] = {"command": {"path": launch["command"], "args": launch["args"]}, "source": "custom"}
    payload["context_servers"] = servers
    _write_json(path, payload)


def _write_codex(path: Path, launch: dict) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if "[mcp_servers.uchenik]" in text:
        return
    block = (
        "\n[mcp_servers.uchenik]\n"
        f"command = {json.dumps(launch['command'], ensure_ascii=False)}\n"
        f"args = {json.dumps(launch['args'], ensure_ascii=False)}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + block, encoding="utf-8")


def _connected(path: Path | None, marker) -> bool:
    if path is None or marker is None or not path.exists():
        return False
    kind, name = marker
    if kind == "toml":
        return f"[mcp_servers.{name}]" in path.read_text(encoding="utf-8")
    try:
        payload = _read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    section = payload.get(kind)
    return isinstance(section, dict) and name in section


def _backup(app_id: str, path: Path) -> Path | None:
    if not path.exists():
        return None
    folder = data_dir() / "connect-backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{app_id}-{path.name}.bak"
    shutil.copy2(path, target)
    return target


def _restore_file(backup: Path | None, path: Path) -> None:
    if backup and backup.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup, path)
        return
    if path.exists():
        path.unlink()


def _state_path() -> Path:
    return data_dir() / "connect-state.json"


def _state() -> dict:
    path = _state_path()
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return found if isinstance(found, dict) else {}


def _write_state(payload: dict) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _remember(app_id: str, backup: Path | None, path: Path) -> None:
    state = _state()
    state[app_id] = {"path": str(path), "backup": str(backup) if backup else ""}
    _write_state(state)
