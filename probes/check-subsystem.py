"""Оба exe внутри установщика Windows должны быть оконными (subsystem 2), не консолью."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GUI = 2


def subsystem(path: Path) -> int:
    data = path.read_bytes()
    if data[:2] != b"MZ":
        raise SystemExit(f"not a pe: {path.name}")
    pe = int.from_bytes(data[0x3C:0x40], "little")
    if data[pe : pe + 4] != b"PE\0\0":
        raise SystemExit(f"not a pe: {path.name}")
    magic = int.from_bytes(data[pe + 24 : pe + 26], "little")
    if magic not in (0x10B, 0x20B):
        raise SystemExit(f"bad optional header: {path.name}")
    return int.from_bytes(data[pe + 24 + 68 : pe + 24 + 70], "little")


def extract(installer: Path, dest: Path) -> None:
    seven = shutil.which("7z") or shutil.which("7z.exe")
    if seven is None:
        candidate = Path(r"C:\Program Files\7-Zip\7z.exe")
        if candidate.is_file():
            seven = str(candidate)
    if seven is None:
        raise SystemExit("7z missing")
    subprocess.run([seven, "x", "-y", f"-o{dest}", str(installer)], check=True)


def main() -> int:
    installer = Path(sys.argv[1])
    if not installer.is_file():
        print("INSTALLER_MISSING", installer)
        return 1
    with tempfile.TemporaryDirectory() as raw:
        dest = Path(raw)
        extract(installer, dest)
        exes = [path for path in dest.rglob("*.exe") if path.name.lower() != installer.name.lower()]
        shell = [path for path in exes if path.name.lower() == "uchenik.exe"]
        core = [path for path in exes if "uchenik-core" in path.name.lower()]
        if not shell or not core:
            print("EXE_MISSING", [path.name for path in exes])
            return 1
        for path in (shell[0], core[0]):
            kind = subsystem(path)
            print(f"SUBSYSTEM {path.name} {kind}")
            if kind != GUI:
                print("CONSOLE_EXE", path.name)
                return 1
    print("SUBSYSTEM_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
