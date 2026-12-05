"""В сборке macOS фреймворк Python представляется системе как «Python».

Меняем только CFBundleName у plist, где он равен Python, до упаковки PyInstaller.
Так сайдкар не называется Python. Сеть при этом не трогаем.
"""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path


def rename(root: Path) -> int:
    changed = 0
    if not root.exists():
        print(f"нет каталога {root}")
        return 0
    for plist in root.rglob("Info.plist"):
        try:
            data = plistlib.loads(plist.read_bytes())
        except (OSError, plistlib.InvalidFileException):
            continue
        name = data.get("CFBundleName")
        if not isinstance(name, str) or name.lower() != "python":
            continue
        data["CFBundleName"] = "Ученик"
        data["CFBundleDisplayName"] = "Ученик"
        try:
            plist.write_bytes(plistlib.dumps(data))
        except OSError as exc:
            print(f"не записан {plist}: {exc}")
            continue
        print(f"переименован {plist}")
        changed += 1
    return changed


def main() -> None:
    prefix = Path(sys.base_prefix)
    print(f"prefix {prefix}")
    print(f"plist python: {rename(prefix)}")


if __name__ == "__main__":
    main()
