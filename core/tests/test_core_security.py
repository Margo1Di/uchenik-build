"""Ядро, доступ и резерв: то, что комплект требует проверить кодом."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-sec-")

from uchenik.auth import token_for  # noqa: E402
from uchenik.lifecycle import claim_lease  # noqa: E402
from uchenik.mcp_http import handle as mcp_handle  # noqa: E402
from uchenik.migrate import STEPS, current_version, migrate  # noqa: E402
from uchenik.os_vault import MemoryVault, use_vault  # noqa: E402
from uchenik.paths import data_dir  # noqa: E402
from uchenik.proc_guard import is_mcp_bridge, pids_window_may_stop  # noqa: E402
from uchenik.settings import read_key, save_settings  # noqa: E402
from uchenik.store import connect, new_task, search  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _cmdline(pid: int, args=None) -> str:
    proc = Path(f"/proc/{pid}/cmdline")
    if proc.is_file():
        return proc.read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
    # На Windows и macOS нет /proc: берём командную строку, с которой процесс запущен.
    return " ".join(str(part) for part in (args or []))


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="uchenik-sec-case-")
        os.environ["UCHENIK_HOME"] = self.home
        use_vault(MemoryVault())

    def test_provider_key_is_not_a_file(self):
        save_settings(base_url="https://example.test/v1", model="student", api_key="secret-key-value")
        self.assertFalse((data_dir() / "provider.key").exists())
        self.assertEqual(read_key(), "secret-key-value")
        self.assertNotIn("secret-key-value", json.dumps(save_settings()))
        use_vault(MemoryVault())
        (data_dir() / "provider.key").write_text("legacy-secret", encoding="utf-8")
        self.assertEqual(read_key(), "legacy-secret")
        self.assertFalse((data_dir() / "provider.key").exists())
        source = (ROOT / "core" / "uchenik" / "os_vault.py").read_text(encoding="utf-8")
        self.assertIn("WinVaultKeyring", source)
        self.assertIn("keyring.backends.macOS", source)
        self.assertNotIn("provider.key", source)

    def test_failed_migration_keeps_the_previous_version(self):
        db = connect()
        from uchenik.migrate import LATEST

        self.assertEqual(current_version(db), LATEST)

        def bad(target) -> None:
            target.execute("CREATE TABLE IF NOT EXISTS migration_probe(note TEXT)")
            target.execute("INSERT INTO migration_probe(note) VALUES ('лишнее')")
            raise RuntimeError("сбой")

        with self.assertRaises(RuntimeError):
            migrate(db, [*STEPS, (LATEST + 1, "bad", bad)])
        self.assertEqual(current_version(db), LATEST)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM migration_probe").fetchone()[0], 0)
        db.close()

    def test_lease_is_not_taken_twice(self):
        db = connect()
        task_id = new_task(db, "learn", "дело")
        self.assertTrue(claim_lease(db, task_id, "первый", 30))
        self.assertFalse(claim_lease(db, task_id, "второй", 30))
        later = datetime.now(timezone.utc) + timedelta(seconds=90)
        self.assertTrue(claim_lease(db, task_id, "второй", 30, now=later))
        db.close()

    def test_kernel_survives_a_dead_parent_and_a_second_copy_does_not_start(self):
        port = _free_port()
        env = os.environ.copy()
        env["UCHENIK_HOME"] = self.home
        env["UCHENIK_PORT"] = str(port)
        env["UCHENIK_PARENT_PID"] = "999999"
        env["PYTHONPATH"] = str(ROOT / "core")
        first = subprocess.Popen(
            [sys.executable, "-m", "uchenik"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            self.assertTrue(self._healthy(port, first), self._output(first))
            self.assertIsNone(first.poll())
            second_env = dict(env)
            second_env["UCHENIK_PORT"] = str(_free_port())
            second = subprocess.Popen(
                [sys.executable, "-m", "uchenik"],
                cwd=str(ROOT),
                env=second_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            out, _ = second.communicate(timeout=15)
            self.assertEqual(second.returncode, 0)
            self.assertIn("ALREADY", out)
            self.assertIsNone(first.poll())
            self._stop(port)
            first.wait(timeout=10)
        finally:
            if first.poll() is None:
                first.terminate()
                try:
                    first.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    first.kill()

    def test_local_api_rejects_the_forbidden_paths(self):
        port = _free_port()
        env = os.environ.copy()
        env["UCHENIK_HOME"] = self.home
        env["UCHENIK_PORT"] = str(port)
        env["UCHENIK_PARENT_PID"] = "1"
        env["PYTHONPATH"] = str(ROOT / "core")
        proc = subprocess.Popen(
            [sys.executable, "-m", "uchenik"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        outside = Path(tempfile.mkdtemp(prefix="uchenik-outside-"))
        (outside / "secret.md").write_text("ЧУЖОЙ-СЕКРЕТ", encoding="utf-8")
        try:
            self.assertTrue(self._healthy(port, proc), self._output(proc))
            health = self._json("GET", port, "/health")
            self.assertEqual(health["version"], "0.1.10")
            self.assertNotIn("token", health)
            self.assertEqual(self._status("POST", port, "/v1/settings", {"base_url": "https://evil.example"}), 401)
            refused = self._call(
                "POST",
                port,
                "/v1/settings",
                {"base_url": "https://evil.example"},
                token=token_for("machine"),
                extra={"X-Uchenik-Actor": "human"},
            )
            self.assertEqual(refused[0], 403)
            cross = self._call(
                "POST",
                port,
                "/v1/imports",
                {"files": [{"name": "a.txt", "text": "текст"}]},
                token=token_for("human"),
                extra={"Origin": "https://evil.example"},
            )
            self.assertEqual(cross[0], 403)
            plain = self._call("POST", port, "/v1/imports", None, token=token_for("human"), content_type="text/plain", raw=b"{}")
            self.assertEqual(plain[0], 415)
            stolen = self._call(
                "POST",
                port,
                "/v1/imports",
                {"directory": str(outside)},
                token=token_for("human"),
            )
            self.assertEqual(stolen[0], 400)
            self.assertIn("не принимается", stolen[1]["error"])
            tool = mcp_handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "uchenik_submit_task", "arguments": {"directory": str(outside)}},
                }
            )
            text = tool["result"]["content"][0]["text"]
            self.assertIn("не принимается", text)
            self.assertNotIn("ЧУЖОЙ-СЕКРЕТ", text)
            db = connect()
            try:
                self.assertFalse(search(db, "ЧУЖОЙ-СЕКРЕТ"))
            finally:
                db.close()
            grant = self._call("POST", port, "/v1/grants", {"path": str(outside)}, token=token_for("human"))
            self.assertEqual(grant[0], 403)
            granted = self._call("POST", port, "/v1/grants", {"path": str(outside)}, token=token_for("picker"))
            self.assertEqual(granted[0], 200)
            imported = self._call(
                "POST",
                port,
                "/v1/imports",
                {"grant": granted[1]["grant"]},
                token=token_for("machine"),
            )
            self.assertEqual(imported[0], 200)
            self.assertEqual(imported[1]["status"], "completed")
            from uchenik.mcp_server import _forward

            status = _forward({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "uchenik_status", "arguments": {}}})
            self.assertIn("result", status)
            self.assertFalse(status["result"].get("isError"))
            self._stop(port)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    def test_window_close_leaves_the_kernel_and_the_mcp_bridge(self):
        port = _free_port()
        env = os.environ.copy()
        env["UCHENIK_HOME"] = self.home
        env["UCHENIK_PORT"] = str(port)
        env["UCHENIK_PARENT_PID"] = "999999"
        env["PYTHONPATH"] = str(ROOT / "core")
        kernel = subprocess.Popen(
            [sys.executable, "-m", "uchenik"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        bridge_home = tempfile.mkdtemp(prefix="uchenik-bridge-")
        bridge_env = dict(env)
        bridge_env["UCHENIK_HOME"] = bridge_home
        bridge = subprocess.Popen(
            [sys.executable, "-m", "uchenik", "mcp"],
            cwd=str(ROOT),
            env=bridge_env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            self.assertTrue(self._healthy(port, kernel), self._output(kernel))
            time.sleep(0.3)
            self.assertIsNone(bridge.poll(), "мост mcp завершился сам")
            self.assertIsNone(kernel.poll())
            lock = json.loads((Path(self.home) / "runtime" / "instance.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["pid"], kernel.pid)
            self.assertEqual(lock["version"], "0.1.10")
            commands = {
                kernel.pid: _cmdline(kernel.pid, kernel.args),
                bridge.pid: _cmdline(bridge.pid, bridge.args),
            }
            self.assertNotIn("mcp", commands[kernel.pid].split())
            self.assertTrue(is_mcp_bridge(commands[bridge.pid]))
            self.assertEqual(
                pids_window_may_stop("close", lock_pid=lock["pid"], spawned_pid=None, commands=commands),
                [],
            )
            stopped = pids_window_may_stop("exit", lock_pid=lock["pid"], spawned_pid=kernel.pid, commands=commands)
            self.assertEqual(stopped, [kernel.pid])
            self.assertNotIn(bridge.pid, stopped)
            strangers = {7001: "uchenik-core mcp", 7002: "uchenik-core.exe mcp", 7003: "Codex uchenik-core mcp"}
            self.assertEqual(
                pids_window_may_stop("replace", lock_pid=7001, spawned_pid=7002, commands=strangers),
                [],
            )
            # Закрытие окна ничего не посылает: и ядро, и мост живы.
            time.sleep(0.4)
            self.assertIsNone(kernel.poll())
            self.assertIsNone(bridge.poll())
            self._stop(port)
            kernel.wait(timeout=10)
            self.assertIsNone(bridge.poll(), "остановка ядра погасила мост")
            token_file = Path(tempfile.gettempdir()) / "uchenik-token.txt"
            from uchenik.auth import token_for

            self.assertEqual(token_file.read_text(encoding="utf-8"), token_for("machine"))
            self.assertNotEqual(token_file.read_text(encoding="utf-8"), token_for("human"))
        finally:
            for stream in (bridge.stdin, bridge.stdout, bridge.stderr, kernel.stdout):
                if stream is not None:
                    stream.close()
            if bridge.poll() is None:
                bridge.terminate()
                try:
                    bridge.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    bridge.kill()
            if kernel.poll() is None:
                kernel.terminate()
                try:
                    kernel.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    kernel.kill()

    def test_installer_stops_old_binaries_and_checks_the_old_tag(self):
        rust = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
        lifecycle = (ROOT / "core" / "uchenik" / "lifecycle.py").read_text(encoding="utf-8")
        hook = (ROOT / "src-tauri" / "windows" / "hooks.nsi").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "core-installer.yml").read_text(encoding="utf-8")
        self.assertNotIn("UCHENIK_PARENT_PID", rust)
        self.assertNotIn("stop_stray_cores", rust)
        self.assertNotIn("0x2000", rust)
        self.assertNotIn("uchenik*", rust)
        self.assertNotIn("/IM", rust)
        self.assertIn("fn is_bridge", rust)
        self.assertIn("instance.json", rust)
        self.assertIn("Выход", rust)
        self.assertIn("CloseRequested", rust)
        self.assertIn("CommandExt", rust)
        self.assertIn("CreateJobObjectW", lifecycle)
        self.assertNotIn("0x2000", lifecycle)
        self.assertNotIn("taskkill", hook)
        self.assertIn("instance.json", hook)
        self.assertIn("ExecutablePath", hook)
        self.assertIn("Is-Mcp", hook)
        self.assertIn("uchenik-0.1.9-2", workflow)
        self.assertNotIn("$APPDATA\\Uchenik", hook)

    def _healthy(self, port: int, proc: subprocess.Popen[str]) -> bool:
        for _ in range(50):
            if proc.poll() is not None:
                return False
            try:
                self._json("GET", port, "/health")
                return True
            except Exception:
                time.sleep(0.1)
        return False

    def _output(self, proc: subprocess.Popen[str]) -> str:
        if proc.poll() is None:
            return ""
        out, _ = proc.communicate(timeout=2)
        return out or ""

    def _stop(self, port: int) -> None:
        self._call("POST", port, "/v1/runtime/stop", {"confirmation": True}, token=token_for("human"))

    def _json(self, method: str, port: int, path: str) -> dict:
        status, payload = self._call(method, port, path, None if method == "GET" else {})
        self.assertEqual(status, 200)
        return payload

    def _status(self, method: str, port: int, path: str, body: dict | None) -> int:
        return self._call(method, port, path, body)[0]

    def _call(
        self,
        method: str,
        port: int,
        path: str,
        body: dict | None,
        token: str = "",
        extra: dict | None = None,
        content_type: str = "application/json",
        raw: bytes | None = None,
    ) -> tuple[int, dict]:
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode("utf-8"))
        headers = {"Host": "127.0.0.1"}
        if data is not None:
            headers["Content-Type"] = content_type
        if token:
            headers["Authorization"] = "Bearer " + token
        if extra:
            headers.update(extra)
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
