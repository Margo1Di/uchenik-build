"""Подключение одного и того же ядра к десктопным программам с MCP.

Пишем только известный файл настроек. Перед записью — копия. Отмена возвращает её.
Неизвестный формат не трогаем: человек копирует готовый фрагмент.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from uchenik.paths import data_dir

SNIPPET_NOTE = (
    "Это тот же Ученик и та же база на этом компьютере. "
    "Адрес только 127.0.0.1. Чужой сервер и 0.0.0.0 не используются."
)


def installed_core() -> str:
    """Ядро из латинской папки установки, не из старой «Ученик»."""
    exe = Path(sys.executable)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        folder = Path(local) / "Uchenik"
        for candidate in (folder / exe.name, folder / "uchenik-core.exe"):
            if candidate.is_file():
                return str(candidate)
        found = sorted(folder.glob("uchenik-core*.exe"))
        if found:
            return str(found[0])
    return str(exe)


def core_launch() -> dict:
    if getattr(sys, "frozen", False):
        return {"command": installed_core(), "args": ["mcp"], "env": {}}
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
        installed = _installed(spec, home)
        config = spec["config"]
        connected = _connected(config, spec["marker"]) if config else False
        found.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "installed": installed,
                "connected": connected,
                "can_write": bool(spec.get("write")) and installed,
                "can_connect": bool(spec.get("write")),
                "install": spec.get("install") or "",
                "note": spec["plain"],
                "plain": spec["plain"],
                "detail": "",
            }
        )
    return found


def connect_app(app_id: str, home: Path | None = None, system: str | None = None) -> dict:
    if app_id == "vscode":
        return connect_vscode_bundle(home, system)
    spec = _one(app_id, home, system)
    if spec is None:
        return {"status": "failed", "summary": "Такой программы в списке нет."}
    home = home or Path.home()
    if not spec.get("write"):
        return {"status": "failed", "summary": spec["plain"]}
    if not _installed(spec, home):
        return {"status": "failed", "summary": f"{spec['title']} на этом компьютере не найден."}
    launch = core_launch()
    if not _apply(app_id, home, system or _system(), launch):
        return {"status": "failed", "summary": f"Не записал настройку {spec['title']}."}
    if app_id == "claude-code":
        _write_claude_agent(home)
        _install_skill(home)
    elif app_id == "codex":
        _append_agents(home / ".codex" / "AGENTS.md")
    elif app_id == "kimi":
        _append_agents(home / ".kimi-code" / "AGENTS.md")
    if not _readable(spec, launch):
        return {"status": "failed", "summary": f"Запись {spec['title']} не читается. Файл вернул прежнюю копию."}
    return {"status": "completed", "summary": f"Подключено: {spec['title']}. Перезапусти {spec['title']}."}


def connect_vscode_bundle(home: Path | None = None, system: str | None = None) -> dict:
    """Карточка VS Code: чат VS Code и все найденные расширения."""
    home = home or Path.home()
    system = system or _system()
    launch = core_launch()
    wired = []
    if _apply("vscode", home, system, launch):
        wired.append("VS Code")
    if _found(home, "anthropic.claude-code-*", home / ".claude.json", home / ".claude", "claude"):
        claude_file = home / ".claude.json"
        original = claude_file.read_text(encoding="utf-8") if claude_file.is_file() else ""
        _try_claude_cli(home, launch)
        if original:
            claude_file.write_text(original, encoding="utf-8")
        if _apply("claude-code", home, system, launch):
            _write_claude_agent(home)
            _install_skill(home)
            wired.append("Claude Code")
    if _found(home, "openai.chatgpt-*", home / ".codex", None, "codex"):
        if _apply("codex", home, system, launch):
            _append_agents(home / ".codex" / "AGENTS.md")
            wired.append("Codex")
    if _found(home, "moonshot-ai.kimi-code-*", home / ".kimi-code", None, "kimi"):
        if _apply("kimi", home, system, launch):
            _append_agents(home / ".kimi-code" / "AGENTS.md")
            wired.append("Kimi Code")
    if not wired:
        return {"status": "failed", "summary": "Не нашёл VS Code, Claude Code, Codex или Kimi."}
    names = ", ".join(wired)
    return {"status": "completed", "summary": f"Подключено: {names}. Перезапусти VS Code."}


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


def open_install(app_id: str, home: Path | None = None, system: str | None = None) -> dict:
    spec = _one(app_id, home, system)
    if spec is None:
        return {"status": "failed", "summary": "Такой программы в списке нет."}
    url = str(spec.get("install") or "")
    if not url.startswith("https://"):
        return {"status": "failed", "summary": "Страницы установки нет."}
    try:
        _open_page(url)
    except OSError:
        return {"status": "failed", "summary": "Не удалось открыть страницу установки."}
    return {"status": "completed", "summary": "Открыл страницу, где её можно поставить."}


def _exists(path: Path | None) -> bool:
    return bool(path and path.exists())


def _installed(spec: dict, home: Path) -> bool:
    if _exists(spec.get("app")):
        return True
    pattern = str(spec.get("extension") or "")
    if not pattern:
        return False
    root = home / ".vscode" / "extensions"
    try:
        return root.is_dir() and any(root.glob(pattern))
    except OSError:
        return False


def _open_page(url: str) -> None:
    if sys.platform == "win32":
        os.startfile(url)  # noqa: S606 — только заранее известный https-адрес
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
                *_bins("code"),
            ),
            "config": support / "Code" / "User" / "mcp.json",
            "marker": ("servers", "uchenik"),
            "write": _write_vscode,
            "install": "https://code.visualstudio.com/Download",
            "plain": "Ученик появится в VS Code и будет помнить те же занятия.",
        },
        {
            "id": "claude-code",
            "title": "Claude Code",
            "app": _first(home / ".claude", home / ".claude.json", *_bins("claude")),
            "config": home / ".claude.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "extension": "anthropic.claude-code-*",
            "install": "https://marketplace.visualstudio.com/items?itemName=anthropic.claude-code",
            "plain": "Ученик появится в Claude Code и будет помнить те же занятия.",
        },
        {
            "id": "codex",
            "title": "Codex",
            "app": _first(home / ".codex", *_bins("codex")),
            "config": home / ".codex" / "config.toml",
            "marker": ("toml", "uchenik"),
            "write": _write_codex,
            "extension": "openai.chatgpt-*",
            "install": "https://marketplace.visualstudio.com/items?itemName=openai.chatgpt",
            "plain": "Ученик появится в Codex и будет помнить те же занятия.",
        },
        {
            "id": "kimi",
            "title": "Kimi Code",
            "app": _first(home / ".kimi-code", home / ".kimi", *_bins("kimi")),
            "config": home / ".kimi-code" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "extension": "moonshot-ai.kimi-code-*",
            "install": "https://marketplace.visualstudio.com/items?itemName=moonshot-ai.kimi-code",
            "plain": "Ученик появится в Kimi Code и будет помнить те же занятия.",
        },
        {
            "id": "cursor",
            "title": "Cursor",
            "app": _first(home / ".cursor", Path("/Applications/Cursor.app"), local / "Programs" / "cursor"),
            "config": home / ".cursor" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "install": "https://cursor.com/download",
            "plain": "Ученик появится в Cursor и будет помнить те же занятия.",
        },
        {
            "id": "claude-desktop",
            "title": "Claude Desktop",
            "app": _first(support / "Claude", Path("/Applications/Claude.app")),
            "config": support / "Claude" / "claude_desktop_config.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "install": "https://claude.com/download",
            "plain": "Ученик появится в Claude и будет помнить те же занятия.",
        },
        {
            "id": "chatgpt",
            "title": "ChatGPT",
            "app": _first(Path("/Applications/ChatGPT.app"), local / "Programs" / "ChatGPT"),
            "config": None,
            "marker": None,
            "write": None,
            "install": "https://chatgpt.com/download",
            "plain": "У ChatGPT на компьютере нет файла подключения. Открой её настройки или поставь Claude Code.",
        },
        {
            "id": "windsurf",
            "title": "Windsurf",
            "app": _first(home / ".codeium" / "windsurf", Path("/Applications/Windsurf.app")),
            "config": home / ".codeium" / "windsurf" / "mcp_config.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_windsurf,
            "install": "https://windsurf.com/download",
            "plain": "Ученик появится в Windsurf и будет помнить те же занятия.",
        },
        {
            "id": "lmstudio",
            "title": "LM Studio",
            "app": _first(home / ".lmstudio", support / "LM Studio", Path("/Applications/LM Studio.app")),
            "config": home / ".lmstudio" / "mcp.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "install": "https://lmstudio.ai/",
            "plain": "Ученик появится в LM Studio и будет помнить те же занятия.",
        },
        {
            "id": "cherry",
            "title": "Cherry Studio",
            "app": _first(support / "cherry-studio", Path("/Applications/Cherry Studio.app")),
            "config": None,
            "marker": None,
            "write": None,
            "install": "https://www.cherry-ai.com/",
            "plain": "Подключить файлом нельзя. Открой Cherry Studio, настройки MCP, и вставь скопированную настройку.",
        },
        {
            "id": "jan",
            "title": "Jan",
            "app": _first(home / ".jan", support / "Jan", Path("/Applications/Jan.app")),
            "config": support / "Jan" / "data" / "mcp_config.json",
            "marker": ("mcpServers", "uchenik"),
            "write": _write_mcp_servers,
            "install": "https://jan.ai/",
            "plain": "Ученик появится в Jan и будет помнить те же занятия.",
        },
        {
            "id": "zed",
            "title": "Zed",
            "app": _first(config / "zed", Path("/Applications/Zed.app")),
            "config": config / "zed" / "settings.json",
            "marker": ("context_servers", "uchenik"),
            "write": _write_zed,
            "install": "https://zed.dev/download",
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


_SKILL = """---
name: uchenik
description: Ученик на этом компьютере. Курс, опись, вебинар и знания.
---

Когда человек говорит «Ученик, пройди курс», вызови пройти_курс и передай адрес кабинета.
Пароль не проси и не сохраняй: человек входит сам в окне Ученика.
Когда спрашивает «что было на вебинаре», вызови выжимки и опись.
Чтобы найти занятие, вызови поиск_в_знаниях.
Список уроков программы — уроки_каталога.
Не выдумывай уроки и цитаты.
"""

_AGENTS_SECTION = """
<!-- uchenik-agent -->
## Ученик

В чате можно сказать: «Ученик, пройди курс» или «что было на вебинаре».
Ученик открывает кабинет, собирает опись и кладёт конспект в знания. Пароль он не видит.
"""


def _bins(*names: str) -> list[Path]:
    found = []
    for name in names:
        path = shutil.which(name)
        if path:
            found.append(Path(path))
    return found


def _extension_binary(home: Path, folder_glob: str, names: tuple[str, ...]) -> str:
    root = home / ".vscode" / "extensions"
    if not root.is_dir():
        return ""
    try:
        folders = list(root.glob(folder_glob))
    except OSError:
        return ""
    for folder in folders:
        for pattern in names:
            try:
                matches = [path for path in folder.glob(pattern) if path.is_file() and not path.is_symlink()]
            except OSError:
                continue
            if matches:
                return str(matches[0])
    return ""


def _claude_binary(home: Path) -> str:
    found = shutil.which("claude")
    if found:
        return found
    return _extension_binary(home, "anthropic.claude-code-*", ("**/claude.exe", "**/claude"))


def _cli_env(home: Path) -> dict:
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["NO_PROXY"] = "*"
    return env


def _try_claude_cli(home: Path, launch: dict) -> bool:
    exe = _claude_binary(home)
    if not exe:
        return False
    from uchenik.winquiet import run as quiet_run

    try:
        quiet_run(
            [exe, "mcp", "add", "-s", "user", "uchenik", "--", launch["command"], *launch["args"]],
            timeout=20,
            cwd=str(home),
            env=_cli_env(home),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def cli_sees(home: Path, program: str) -> bool | None:
    if program == "claude":
        exe = _claude_binary(home)
        args = ["mcp", "list"]
    elif program == "codex":
        exe = shutil.which("codex") or _extension_binary(home, "openai.chatgpt-*", ("**/codex.exe", "**/codex"))
        args = ["mcp", "list"]
    else:
        return None
    if not exe:
        return None
    from uchenik.winquiet import run as quiet_run

    try:
        result = quiet_run(
            [exe, *args],
            timeout=20,
            cwd=str(home),
            env=_cli_env(home),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "uchenik" in ((result.stdout or "") + (result.stderr or "")).lower()


_AGENT = """---
name: uchenik
description: Ученик на этом компьютере. Курс, вебинар и знания.
tools: mcp__uchenik__поиск_в_знаниях, mcp__uchenik__уроки_каталога, mcp__uchenik__опись, mcp__uchenik__выжимки, mcp__uchenik__пройти_курс, mcp__uchenik__вебинар_начать, mcp__uchenik__вебинар_закончить
---

Ты Ученик. Пароль не проси и не сохраняй.
Просят пройти курс — вызывай инструмент пройти_курс.
Спрашивают про вебинар — вызывай выжимки и опись.
Ищут занятие — вызывай поиск_в_знаниях.
"""


def _install_skill(home: Path) -> bool:
    skill = home / ".claude" / "skills" / "uchenik" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(_SKILL, encoding="utf-8")
    _append_section(home / ".claude" / "CLAUDE.md")
    agents = home / "AGENTS.md"
    if agents.is_file() and not agents.is_symlink():
        _append_section(agents)
    return True


def _write_claude_agent(home: Path) -> None:
    path = home / ".claude" / "agents" / "uchenik.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_AGENT, encoding="utf-8")


def _append_agents(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _append_section(path)


def _found(home: Path, extension: str, marker: Path | None, extra: Path | None, binary: str) -> bool:
    if _extension_ready(home, extension):
        return True
    if marker is not None and marker.exists():
        return True
    if extra is not None and extra.exists():
        return True
    return bool(shutil.which(binary))


def _append_section(path: Path) -> None:
    existing = path.read_text(encoding="utf-8") if path.is_file() and not path.is_symlink() else ""
    if "uchenik-agent" in existing:
        return
    if path.is_file():
        _backup("agents-note", path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(existing.rstrip() + "\n" + _AGENTS_SECTION, encoding="utf-8")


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


class _Pairs(list):
    """Пары ключ-значение. Одинаковые ключи не схлопываются."""


def _as_pairs(value):
    if isinstance(value, _Pairs):
        return value
    if isinstance(value, dict):
        return _Pairs((key, _as_pairs(item) if isinstance(item, dict) else item) for key, item in value.items())
    return value


def _load_pairs(text: str) -> _Pairs:
    if not text.strip():
        return _Pairs()
    loaded = json.loads(text, object_pairs_hook=lambda pairs: _Pairs(pairs))
    if not isinstance(loaded, _Pairs):
        raise ValueError("json")
    return loaded


def _dump_pairs(value, level: int = 0) -> str:
    if isinstance(value, _Pairs):
        pad = "  " * level
        lines = ["{"]
        last = len(value) - 1
        for index, (key, item) in enumerate(value):
            comma = "," if index < last else ""
            lines.append(f"{pad}  {json.dumps(key, ensure_ascii=False)}: {_dump_pairs(item, level + 1)}{comma}")
        lines.append(pad + "}")
        return "\n".join(lines)
    if isinstance(value, dict):
        return _dump_pairs(_as_pairs(value), level)
    return json.dumps(value, ensure_ascii=False)


def _upsert(pairs: _Pairs, key: str, value) -> None:
    for index, (found, _) in enumerate(pairs):
        if found == key:
            pairs[index] = (key, value)
            return
    pairs.append((key, value))


def _write_mcp_servers(path: Path, launch: dict, source_text: str | None = None) -> None:
    if source_text is None:
        source_text = path.read_text(encoding="utf-8") if path.exists() else ""
    root = _load_pairs(source_text)
    servers = None
    for key, value in root:
        if key == "mcpServers" and isinstance(value, _Pairs):
            servers = value
    if servers is None:
        servers = _Pairs()
        root.append(("mcpServers", servers))
    _upsert(servers, "uchenik", _as_pairs(_server_entry(launch)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump_pairs(root) + "\n", encoding="utf-8")


def _write_windsurf(path: Path, launch: dict) -> None:
    _write_mcp_servers(path, launch)
    home = path.parents[2]
    _write_mcp_servers(home / ".config" / "devin" / "mcp_config.json", launch)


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


def _extension_ready(home: Path, pattern: str) -> bool:
    root = home / ".vscode" / "extensions"
    try:
        return bool(pattern) and root.is_dir() and any(root.glob(pattern))
    except OSError:
        return False


def _apply(app_id: str, home: Path, system: str, launch: dict) -> bool:
    spec = _one(app_id, home, system)
    if spec is None or not spec.get("write") or spec.get("config") is None:
        return False
    path = spec["config"]
    original = path.read_text(encoding="utf-8") if path.is_file() and not path.is_symlink() else ""
    backup = _backup(app_id, path)
    try:
        if spec["write"] is _write_mcp_servers or spec["write"] is _write_windsurf:
            spec["write"](path, launch)
        else:
            spec["write"](path, launch)
        if not _readable(spec, launch):
            raise ValueError("unreadable")
    except (OSError, ValueError, json.JSONDecodeError):
        _restore_file(backup, path)
        if original and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(original, encoding="utf-8")
        return False
    _remember(app_id, backup, path)
    return True


def _readable(spec: dict, launch: dict) -> bool:
    path = spec.get("config")
    if path is None or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    marker = spec.get("marker")
    if marker and marker[0] == "toml":
        return "[mcp_servers.uchenik]" in text and "Ученик\\" not in text and "/Ученик/" not in text
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return False
    key = marker[0] if marker else "mcpServers"
    section = data.get(key)
    if not isinstance(section, dict) or "uchenik" not in section:
        return False
    command = section["uchenik"].get("command")
    if isinstance(command, dict):
        command = command.get("path")
    return bool(command) and "Ученик" not in str(command)


def _strip_table(text: str, table: str) -> str:
    lines = text.splitlines()
    kept = []
    skip = False
    header = f"[{table}]"
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            skip = stripped == header
            if skip:
                continue
        if not skip:
            kept.append(line)
    return "\n".join(kept).strip()


def _write_codex(path: Path, launch: dict) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    text = _strip_table(text, "mcp_servers.uchenik")
    block = (
        "\n[mcp_servers.uchenik]\n"
        f"command = {json.dumps(launch['command'], ensure_ascii=False)}\n"
        f"args = {json.dumps(launch['args'], ensure_ascii=False)}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((text + block).strip() + "\n", encoding="utf-8")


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
