"""Мост MCP: stdio клиента → уже запущенное ядро.

Процесс не открывает базу. Если ядра нет, инструмент честно говорит, что Ученик не запущен.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

_LOOPBACK = ("http://127.0.0.1:", "http://localhost:")


def main() -> None:
    sys.stdout.flush()
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        found = _read_message(stdin)
        if found is None:
            return
        framing, message = found
        if message is None:
            continue
        response = _forward(message)
        if "id" not in message or message.get("id") is None:
            continue
        if not response:
            continue
        _write_message(stdout, response, framing)


def _forward(message: dict) -> dict:
    url = _core_url() + "/mcp"
    payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Host": "127.0.0.1", "Accept": "application/json"}
    token = _token()
    if token:
        headers["X-Uchenik-Token"] = token
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            found = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            found = None
        if isinstance(found, dict) and ("error" in found or "result" in found):
            return found
        return _fail(message, "Ядро ответило ошибкой.")
    except (OSError, urllib.error.URLError, TimeoutError):
        return _fail(message, "Ученик не запущен. Открой окно Ученика и повтори.")
    if not raw:
        return {}
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return _fail(message, "Ядро ответило не тем форматом.")
    return found if isinstance(found, dict) else _fail(message, "Ядро ответило не тем форматом.")


def _core_url() -> str:
    forced = os.environ.get("UCHENIK_CORE_URL", "").strip().rstrip("/")
    if forced.startswith(_LOOPBACK):
        return forced
    return f"http://127.0.0.1:{_port()}"


def _port() -> int:
    try:
        from uchenik.lifecycle import read_instance

        found = read_instance().get("port")
        if isinstance(found, int) and 1 <= found <= 65535:
            return found
    except (OSError, ValueError, ImportError):
        pass
    path = Path(tempfile.gettempdir()) / "uchenik-port.txt"
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return 8765
    if raw.isdigit() and 1 <= int(raw) <= 65535:
        return int(raw)
    return 8765


def _token() -> str:
    env = os.environ.get("UCHENIK_TOKEN", "").strip()
    if env:
        return env
    try:
        from uchenik.auth import token_path

        machine = token_path("machine")
        if machine.is_file() and not machine.is_symlink():
            found = machine.read_text(encoding="utf-8").strip()
            if found:
                return found
    except (OSError, ValueError, ImportError):
        pass
    path = Path(tempfile.gettempdir()) / "uchenik-token.txt"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _fail(message: dict, text: str) -> dict:
    if "id" not in message or message.get("id") is None:
        return {}
    return {"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32000, "message": text}}


def _read_message(stream):
    while True:
        line = stream.readline()
        if not line:
            return None
        if not line.strip():
            continue
        if line.lstrip().startswith(b"{"):
            try:
                found = json.loads(line.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                return None
            return "line", found if isinstance(found, dict) else None
        headers = {}
        current = line
        while current not in (b"\r\n", b"\n"):
            if b":" in current:
                name, value = current.split(b":", 1)
                headers[name.strip().lower()] = value.strip()
            current = stream.readline()
            if not current:
                return None
        length = int(headers.get(b"content-length") or b"0")
        if length <= 0 or length > 8_000_000:
            return None
        body = stream.read(length)
        if len(body) != length:
            return None
        try:
            found = json.loads(body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            return None
        return "length", found if isinstance(found, dict) else None


def _write_message(stream, payload: dict, framing: str) -> None:
    if framing == "line":
        stream.write(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
        stream.flush()
        return
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    stream.flush()
