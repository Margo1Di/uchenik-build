"""На собранном приложении во вкладке «Учёба» должно быть не меньше 10 карточек."""

from __future__ import annotations

import json
import sys
import urllib.request


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/v1/program"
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
