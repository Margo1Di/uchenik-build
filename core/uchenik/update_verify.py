"""Проверка выпуска: хеш файла и подпись списка хешей.

Сертификат не покупается. Подпись — Ed25519. Закрытый ключ в программу
и в репозиторий не входит. Пока открытый ключ не положен рядом с программой,
выпуск не считается проверенным и к установке не предлагается.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_OVERRIDE: bytes | None = None
_OVERRIDE_SET = False


def use_public_key(raw: bytes | None) -> None:
    global _OVERRIDE, _OVERRIDE_SET
    _OVERRIDE = raw
    _OVERRIDE_SET = True


def reset_public_key() -> None:
    global _OVERRIDE, _OVERRIDE_SET
    _OVERRIDE = None
    _OVERRIDE_SET = False


def load_public_key() -> bytes | None:
    if _OVERRIDE_SET:
        return _OVERRIDE
    path = Path(__file__).with_name("update_public.key")
    if not path.is_file() or path.is_symlink():
        return None
    raw = path.read_bytes().strip()
    if len(raw) != 32:
        return None
    return raw


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_sums(text: str, filename: str) -> str:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1] == filename and len(parts[0]) == 64:
            return parts[0].lower()
    return ""


def checksum_line(digest: str, filename: str) -> bytes:
    return f"{digest}  {filename}\n".encode("utf-8")


def verify_signature(message: bytes, signature: bytes | None, public_key: bytes | None) -> str:
    if not signature:
        return "missing"
    if not public_key:
        return "no_key"
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except Exception:
        return "bad"
    return "ok"


def verdict(path: Path, filename: str, sums_text: str, signature: bytes | None) -> dict:
    digest = parse_sums(sums_text, filename)
    actual = file_sha256(path) if path.is_file() else ""
    hash_ok = bool(digest) and digest == actual
    signature_state = verify_signature(checksum_line(digest, filename), signature, load_public_key()) if digest else "missing"
    verified = hash_ok and signature_state == "ok"
    return {
        "hash_ok": hash_ok,
        "signature": signature_state,
        "verified": verified,
    }
