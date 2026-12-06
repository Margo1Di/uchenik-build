"""Проверка собранного ядра: Штирлиц, речь на кириллическом профиле, модель, MCP."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def run(exe: str, args: list[str], home: Path, timeout: int = 180) -> int:
    env = os.environ.copy()
    env["UCHENIK_HOME"] = str(home)
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run([exe, *args], env=env, timeout=timeout, cwd=str(Path.cwd()))
    return completed.returncode


def main() -> int:
    exe, home_text, wav_text = sys.argv[1:]
    home = Path(home_text) / "Профиль-Ученика"
    home.mkdir(parents=True, exist_ok=True)
    tdata = home / "tdata"
    tdata.mkdir(exist_ok=True)
    (tdata / "key_datas").write_bytes(b"not-a-real-key")
    bundle = home / "bundle.json"
    if run(exe, ["bundle-check", str(bundle)], home) != 0:
        print("BUNDLE_CHECK_FAILED")
        if bundle.is_file():
            print(bundle.read_text(encoding="utf-8"))
        return 1
    report = json.loads(bundle.read_text(encoding="utf-8"))
    if not report.get("ok"):
        print("BUNDLE_INCOMPLETE", report)
        return 1
    telegram = home / "telegram.json"
    if run(exe, ["telegram-probe", str(tdata), str(telegram)], home) != 0:
        print("TELEGRAM_PROBE_FAILED")
        if telegram.is_file():
            print(telegram.read_text(encoding="utf-8"))
        return 1
    heard = home / "heard.json"
    wav = Path(wav_text)
    if run(exe, ["voice-transcribe", str(wav), str(heard)], home, timeout=240) != 0:
        print("VOICE_FAILED")
        if heard.is_file():
            print(heard.read_text(encoding="utf-8"))
        return 1
    payload = json.loads(heard.read_text(encoding="utf-8"))
    text = str(payload.get("text") or "").strip()
    print("HEARD", text[:120])
    if not payload.get("ok") or not text:
        print("VOICE_EMPTY", payload)
        return 1
    print("FROZEN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
