from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from urllib.parse import urlsplit

from uchenik.paths import data_dir

DEFAULT_BASE = "https://api.openai.com/v1"


def _settings_path() -> Path:
    return data_dir() / "settings.json"


def _key_path() -> Path:
    return data_dir() / "provider.key"


def _write_private(path: Path, payload: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def load_public() -> dict:
    path = _settings_path()
    raw = {"base_url": DEFAULT_BASE, "model": ""}
    if path.is_file() and not path.is_symlink():
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = {}
        if isinstance(found, dict):
            if isinstance(found.get("base_url"), str):
                raw["base_url"] = found["base_url"]
            if isinstance(found.get("model"), str):
                raw["model"] = found["model"]
    raw["key_set"] = _key_path().is_file() and not _key_path().is_symlink() and _key_path().stat().st_size > 0
    raw["balance"] = {
        "status": "unknown",
        "amount": None,
        "currency": None,
        "note": "Баланс неизвестен. Ядро не запрашивает счёт и не выдумывает сумму.",
    }
    return raw


def read_key() -> str:
    path = _key_path()
    if not path.is_file() or path.is_symlink():
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def validate_base_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Адрес провайдера должен быть http(s) без пароля в ссылке.")
    return value.strip().rstrip("/")


def save_settings(*, base_url: str | None = None, model: str | None = None, api_key: str | None = None, clear_key: bool = False) -> dict:
    current = load_public()
    if base_url is not None:
        current["base_url"] = validate_base_url(base_url)
    if model is not None:
        current["model"] = model.strip()[:120]
    _write_private(
        _settings_path(),
        json.dumps({"base_url": current["base_url"], "model": current["model"]}, ensure_ascii=False).encode("utf-8"),
    )
    if clear_key:
        key_file = _key_path()
        if key_file.exists() and not key_file.is_symlink():
            key_file.unlink()
    elif api_key is not None and api_key.strip():
        _write_private(_key_path(), api_key.strip().encode("utf-8"))
    return load_public()
