"""Три кнопки вебинара оставляют запись в знаниях запущенного приложения."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path


def core_base() -> str:
    port = os.environ.get("UCHENIK_PORT", "8765")
    path = Path(tempfile.gettempdir()) / "uchenik-port.txt"
    if path.is_file():
        raw = path.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            port = raw
    return f"http://127.0.0.1:{port}"


def _token() -> str:
    homes = []
    if os.environ.get("UCHENIK_HOME"):
        homes.append(Path(os.environ["UCHENIK_HOME"]))
    if os.environ.get("APPDATA"):
        homes.append(Path(os.environ["APPDATA"]) / "Uchenik")
    homes.append(Path.home() / ".local" / "share" / "uchenik")
    for home in homes:
        path = home / "runtime" / "human.token"
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
    return ""


def call(path: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        core_base() + path,
        data=data,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + _token(), "Host": "127.0.0.1"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def documents() -> list:
    request = urllib.request.Request(
        core_base() + "/v1/documents",
        headers={"Authorization": "Bearer " + _token(), "Host": "127.0.0.1"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if isinstance(payload, dict):
        return payload.get("documents") or payload.get("items") or []
    return payload if isinstance(payload, list) else []


def main() -> int:
    before = len(documents())
    shot = call("/v1/capture", {})
    if "Сохранено" not in str(shot.get("summary") or "") and shot.get("status") == "failed":
        print("SHOT_FAILED", shot)
        return 1
    kept = call("/v1/webinar", {"keep": True})
    if "Сохранено" not in str(kept.get("summary") or ""):
        print("KEEP_FAILED", kept)
        return 1
    asked = call("/v1/webinar", {"ask": True})
    answer = str(asked.get("summary") or asked.get("answer") or "")
    if "подключи нейросеть" not in answer and not answer.strip():
        print("ASK_FAILED", asked)
        return 1
    after = documents()
    if len(after) < before + 3:
        print("KNOWLEDGE_MISSING", before, len(after))
        return 1
    print("ACTIONS_OK", len(after) - before)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
