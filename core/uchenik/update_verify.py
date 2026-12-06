"""Проверка выпуска: хеш файла и подпись списка хешей.

Сертификат не покупается. Подпись — Ed25519. Закрытый ключ в программу
и в репозиторий не входит. Пока открытый ключ не положен рядом с программой,
выпуск не считается проверенным и к установке не предлагается.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_OVERRIDE: str | None = None
_OVERRIDE_SET = False


def use_public_key(raw: str | None) -> None:
    global _OVERRIDE, _OVERRIDE_SET
    _OVERRIDE = raw
    _OVERRIDE_SET = True


def reset_public_key() -> None:
    global _OVERRIDE, _OVERRIDE_SET
    _OVERRIDE = None
    _OVERRIDE_SET = False


def load_public_key() -> str:
    if _OVERRIDE_SET:
        return _OVERRIDE or ""
    path = Path(__file__).with_name("update_public.key")
    if not path.is_file() or path.is_symlink():
        return ""
    return path.read_text(encoding="utf-8")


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


def _b64_line(text: str) -> bytes:
    import base64

    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("untrusted comment:") and not stripped.startswith("trusted comment:"):
            try:
                return base64.b64decode(stripped)
            except Exception:
                continue
    return b""


def _public_key_bytes(public_text: str) -> bytes:
    raw = _b64_line(public_text)
    if len(raw) != 42 or raw[:2] != b"Ed":
        return b""
    return raw[10:]


def verify_minisign(message: bytes, signature: bytes | str | None, public_text: str) -> str:
    """Проверка подписи minisign (предхеш Blake2b). Подпись создаёт программа minisign."""
    if not signature:
        return "missing"
    if not public_text:
        return "no_key"
    text = signature.decode("utf-8") if isinstance(signature, bytes) else signature
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 4:
        return "bad"
    import base64

    try:
        blob = base64.b64decode(lines[1])
        comment = lines[2].split(": ", 1)[1]
        comment_sig = base64.b64decode(lines[3])
        public = _b64_line(public_text)
    except Exception:
        return "bad"
    if len(blob) != 74 or blob[:2] != b"ED" or len(public) != 42 or public[:2] != b"Ed":
        return "bad"
    if blob[2:10] != public[2:10] or len(comment_sig) != 64:
        return "bad"
    signature_bytes = blob[10:]
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        key = Ed25519PublicKey.from_public_bytes(public[10:])
        key.verify(signature_bytes, hashlib.blake2b(message).digest())
        key.verify(comment_sig, signature_bytes + comment.encode("utf-8"))
    except Exception:
        return "bad"
    return "ok"


def verdict(path: Path, filename: str, sums_text: str, signature: bytes | None) -> dict:
    digest = parse_sums(sums_text, filename)
    actual = file_sha256(path) if path.is_file() else ""
    hash_ok = bool(digest) and digest == actual
    signature_state = verify_minisign(sums_text.encode("utf-8"), signature, load_public_key()) if digest else "missing"
    verified = hash_ok and signature_state == "ok"
    return {
        "hash_ok": hash_ok,
        "signature": signature_state,
        "verified": verified,
    }
