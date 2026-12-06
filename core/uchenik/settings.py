from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from urllib.parse import urlsplit

from uchenik.os_vault import VaultError, vault
from uchenik.paths import data_dir


def _settings_path() -> Path:
    return data_dir() / "settings.json"


def _key_path() -> Path:
    return data_dir() / "provider.key"


def _forget_key_file() -> None:
    path = _key_path()
    if path.is_symlink() or not path.exists():
        return
    path.unlink()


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


SELLERS = (
    ("deepseek", "DeepSeek", "https://api.deepseek.com"),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    ("moonshot", "Kimi / Moonshot", "https://api.moonshot.ai/v1"),
    ("zai", "Z.ai / GLM", "https://api.z.ai/api/paas/v4"),
    ("minimax", "MiniMax", "https://api.minimax.io/v1"),
    ("openai", "OpenAI", "https://api.openai.com/v1"),
    ("other", "Другой продавец", ""),
)


def seller_url(seller: str) -> str:
    for key, _title, url in SELLERS:
        if key == seller:
            return url
    return ""


def load_public() -> dict:
    path = _settings_path()
    raw = {"base_url": "", "model": "", "seller": ""}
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
            if isinstance(found.get("seller"), str):
                raw["seller"] = found["seller"]
    raw["key_set"] = bool(read_key())
    raw["key_storage"] = "os" if raw["key_set"] else "none"
    try:
        from uchenik.autostart import enabled as autostart_enabled

        raw["autostart"] = autostart_enabled()
    except OSError:
        raw["autostart"] = False
    raw["sellers"] = [{"id": key, "title": title} for key, title, _url in SELLERS]
    try:
        from uchenik.mind import route_label

        raw["mind_label"] = route_label()
    except Exception:
        raw["mind_label"] = "свой ключ" if raw["key_set"] else "пока не выбрано"
    raw["balance"] = {
        "status": "unknown",
        "amount": None,
        "currency": None,
        "note": "Сумму на счёте я не смотрю.",
    }
    return raw


def read_key() -> str:
    try:
        stored = vault().get("api_key") or ""
    except VaultError:
        stored = ""
    if stored:
        _forget_key_file()
        return stored
    path = _key_path()
    if not path.is_file() or path.is_symlink():
        return ""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if not text:
        _forget_key_file()
        return ""
    try:
        vault().set("api_key", text)
    except VaultError:
        return ""
    _forget_key_file()
    return text


def validate_base_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Напиши адрес с http:// или https://. Пароль в ссылку не вставляй.")
    return value.strip().rstrip("/")


def save_settings(*, base_url: str | None = None, model: str | None = None, api_key: str | None = None, clear_key: bool = False, seller: str | None = None) -> dict:
    current = load_public()
    if seller:
        current["seller"] = seller.strip()[:40]
        url = seller_url(current["seller"])
        if url:
            current["base_url"] = url
    if base_url is not None and str(base_url).strip():
        current["base_url"] = validate_base_url(base_url)
    if model is not None and str(model).strip():
        current["model"] = model.strip()[:120]
    key_text = read_key()
    if api_key is not None and api_key.strip():
        key_text = api_key.strip()
    if key_text and current["base_url"] and not current["model"]:
        picked = _first_model(current["base_url"], key_text)
        if picked:
            current["model"] = picked
    _write_private(
        _settings_path(),
        json.dumps(
            {"base_url": current["base_url"], "model": current["model"], "seller": current.get("seller") or ""},
            ensure_ascii=False,
        ).encode("utf-8"),
    )
    if clear_key:
        try:
            vault().delete("api_key")
        except VaultError:
            pass
        _forget_key_file()
    elif api_key is not None and api_key.strip():
        try:
            vault().set("api_key", api_key.strip())
        except VaultError as exc:
            raise ValueError("Ключ не сохранён: системное хранилище его не приняло. В файл он не записан.") from exc
        _forget_key_file()
    return load_public()


def _first_model(base_url: str, api_key: str) -> str:
    try:
        from openai import OpenAI

        page = OpenAI(api_key=api_key, base_url=base_url, timeout=12, max_retries=0).models.list()
        rows = list(getattr(page, "data", []) or [])
    except Exception:
        return ""
    if not rows:
        return ""
    return str(getattr(rows[0], "id", "") or "")[:120]
