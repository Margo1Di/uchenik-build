"""На собранном приложении во вкладке «Учёба» должно быть не меньше 10 карточек."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path


def core_port() -> str:
    path = Path(tempfile.gettempdir()) / "uchenik-port.txt"
    if path.is_file():
        raw = path.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            return raw
    return os.environ.get("UCHENIK_PORT", "8765")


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


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else f"http://127.0.0.1:{core_port()}/v1/program"
    token = _token()
    if not token:
        print("CATALOG_NO_TOKEN")
        return 1
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Host": "127.0.0.1"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.load(response)
    except Exception as exc:
        print(f"CATALOG_UNREACHABLE {exc.__class__.__name__}")
        return 1
    lessons = data.get("lessons") if isinstance(data, dict) else None
    count = len(lessons) if isinstance(lessons, list) else 0
    print(f"CATALOG {count}")
    if count < 10:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
