"""Пишет SHA256SUMS и, если задан секрет, подписывает его в формате minisign.

Подпись считает уже установленная библиотека cryptography. Программа minisign не нужна.
Значение UPDATE_SIGNING_KEY не печатается. Это файл секретного ключа minisign целиком, без пароля.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))

from uchenik.update_verify import sign_minisign  # noqa: E402

SKIP = {"SHA256SUMS", "SHA256SUMS.sig"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sums(folder: Path) -> Path:
    lines = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.name not in SKIP and not path.is_symlink():
            lines.append(f"{_sha256(path)}  {path.name}")
    target = folder / "SHA256SUMS"
    target.write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8")
    return target


def _redact(text: str) -> str:
    secret = os.environ.get("UPDATE_SIGNING_KEY") or ""
    if secret:
        text = text.replace(secret, "[скрыто]")
    return text


def sign(sums: Path, signature: Path) -> int:
    secret = os.environ.get("UPDATE_SIGNING_KEY") or ""
    if not secret.strip():
        print("UPDATE_SIGNING_KEY не задан, файл без подписи.")
        return 0
    try:
        text = sign_minisign(sums.read_bytes(), secret)
    except ValueError as exc:
        sys.stderr.write(_redact(str(exc)) + "\n")
        return 1
    signature.write_text(text, encoding="utf-8", newline="\n")
    print("Подпись SHA256SUMS.sig готова.")
    return 0


def main() -> int:
    if len(sys.argv) != 2:
        print("Нужна папка с файлами выпуска.", file=sys.stderr)
        return 2
    folder = Path(sys.argv[1])
    if not folder.is_dir():
        print("Папки выпуска нет.", file=sys.stderr)
        return 2
    sums = write_sums(folder)
    return sign(sums, folder / "SHA256SUMS.sig")


if __name__ == "__main__":
    raise SystemExit(main())
