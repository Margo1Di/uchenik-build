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


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else f"http://127.0.0.1:{core_port()}/v1/program"
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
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
