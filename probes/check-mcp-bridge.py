"""Мост собранной или исходной программы отвечает ядру, не открывая свою базу."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    argv = sys.argv[1:]
    if not argv:
        argv = [sys.executable, "-m", "uchenik"]
    return prove(argv)


def prove(argv: list[str]) -> int:
    core_home = Path(tempfile.mkdtemp(prefix="uchenik-bridge-core-"))
    bridge_home = Path(tempfile.mkdtemp(prefix="uchenik-bridge-proc-"))
    port = _port()
    env = os.environ.copy()
    env["UCHENIK_HOME"] = str(core_home)
    env["UCHENIK_PORT"] = str(port)
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    env["PYTHONPATH"] = str(ROOT / "core")
    env.pop("UCHENIK_TOKEN", None)
    core = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    child = None
    try:
        if not _wait_health(port):
            print("CORE_DOWN")
            return 1
        bridge_env = dict(env)
        bridge_env["UCHENIK_HOME"] = str(bridge_home)
        bridge_env["UCHENIK_CORE_URL"] = f"http://127.0.0.1:{port}"
        machine = core_home / "runtime" / "machine.token"
        if machine.is_file():
            # Мост в отдельной папке данных: секрет машины передаём явно, как настройка клиента.
            bridge_env["UCHENIK_TOKEN"] = machine.read_text(encoding="utf-8").strip()
        child = subprocess.Popen(
            [*argv, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=bridge_env,
        )
        assert child.stdin is not None and child.stdout is not None
        child.stdin.write(_frame({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
        child.stdin.write(
            _frame(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "uchenik_submit_task", "arguments": {"intent": "проверить мост"}},
                }
            )
        )
        child.stdin.write(
            _frame(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "uchenik_status", "arguments": {}},
                }
            )
        )
        child.stdin.flush()
        started = _read(child.stdout)
        if started.get("result", {}).get("serverInfo", {}).get("name") != "uchenik":
            print("BRIDGE_INIT", started)
            return 1
        task = json.loads(_read(child.stdout)["result"]["content"][0]["text"])
        if task.get("status") != "queued" or task.get("done"):
            print("BRIDGE_TASK", task)
            return 1
        status = json.loads(_read(child.stdout)["result"]["content"][0]["text"])
        if status.get("core") != "running" or not status.get("version"):
            print("BRIDGE_STATUS", status)
            return 1
        if (bridge_home / "uchenik.sqlite").exists():
            print("BRIDGE_OPENED_DB")
            return 1
        print("BRIDGE_OK", status.get("version"))
        return 0
    except (OSError, KeyError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print("BRIDGE_FAILED", exc.__class__.__name__)
        return 1
    finally:
        if child is not None:
            if child.stdin:
                child.stdin.close()
            if child.stdout:
                child.stdout.close()
            child.kill()
            child.wait(timeout=5)
        _stop(core)


def _port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _wait_health(port: int) -> bool:
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.5) as response:
                body = json.loads(response.read().decode("utf-8"))
            if body.get("name") == "uchenik":
                return True
        except (OSError, json.JSONDecodeError):
            time.sleep(0.2)
    return False


def _stop(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        subprocess.run(["taskkill", "/F", "/IM", "uchenik-core.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    try:
        os.killpg(proc.pid, 15)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def _frame(payload: dict) -> bytes:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def _read(stream) -> dict:
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            raise OSError("closed")
        if line in (b"\r\n", b"\n"):
            break
        name, value = line.split(b":", 1)
        headers[name.strip().lower()] = value.strip()
    length = int(headers[b"content-length"])
    return json.loads(stream.read(length).decode("utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
