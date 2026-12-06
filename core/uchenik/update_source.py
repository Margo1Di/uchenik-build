"""Откуда брать выпуски. Меняется одной константой. Токена в коде нет.

Закрытый репозиторий читается через уже выполненный вход gh на компьютере ученика.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys

from uchenik import __version__
from uchenik.paths import data_dir
from uchenik.update_verify import verdict

UPDATE_REPOSITORY = "Margo1Di/uchenik"
INVITE = "Прими приглашение в кабинете"

_REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
_VERSION_RE = re.compile(r"\d+\.\d+\.\d+\Z")
_TAG_RE = re.compile(r"uchenik-v?\d+\.\d+\.\d+(?:-[A-Za-z0-9._]+)?\Z")
_TOKEN_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


def version_from_tag(tag: str) -> str:
    for prefix in ("uchenik-v", "uchenik-"):
        if tag.startswith(prefix):
            number = tag[len(prefix):].split("-", 1)[0]
            if _VERSION_RE.fullmatch(number):
                return number
    return ""


def version_key(version: str) -> tuple[int, ...]:
    if not _VERSION_RE.fullmatch(version):
        return ()
    return tuple(int(part) for part in version.split("."))


def asset_name(version: str, platform_name: str | None = None, machine: str | None = None) -> str:
    if not _VERSION_RE.fullmatch(version):
        return ""
    system = platform_name if platform_name is not None else sys.platform
    cpu = (machine if machine is not None else platform.machine()).lower()
    if system == "win32":
        suffix = "windows-setup.exe"
    elif system == "darwin":
        suffix = "mac-apple-silicon.dmg" if cpu in {"arm64", "aarch64"} else "mac-intel.dmg"
    else:
        return ""
    return f"Uchenik_{version}_{suffix}"


def _gh_env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in _TOKEN_ENV}
    env["GH_PROMPT_DISABLED"] = "1"
    return env


def _run_gh(args: list[str], timeout: int) -> subprocess.CompletedProcess[str] | None:
    if not _REPO_RE.fullmatch(UPDATE_REPOSITORY):
        return None
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        from uchenik.winquiet import run as quiet_run

        return quiet_run(
            [gh, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_gh_env(),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _invite(current: str) -> dict:
    return {"status": "failed", "summary": INVITE, "current": current}


def _releases() -> tuple[list[dict] | None, dict | None]:
    current = __version__
    if not _REPO_RE.fullmatch(UPDATE_REPOSITORY):
        return None, {"status": "failed", "summary": "Источник обновлений задан неверно.", "current": current}
    result = _run_gh(
        ["release", "list", "--repo", UPDATE_REPOSITORY, "--limit", "20", "--json", "tagName,isDraft"],
        timeout=30,
    )
    if result is None or result.returncode != 0:
        return None, _invite(current)
    try:
        found = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None, _invite(current)
    if not isinstance(found, list):
        return None, _invite(current)
    return found, None


def _newest(found: list[dict]) -> tuple[str, str]:
    best_version = ""
    best_tag = ""
    for item in found:
        if not isinstance(item, dict) or item.get("isDraft"):
            continue
        tag = str(item.get("tagName") or "")
        version = version_from_tag(tag)
        if not version or not _TAG_RE.fullmatch(tag):
            continue
        if not best_version or version_key(version) > version_key(best_version):
            best_version = version
            best_tag = tag
    return best_version, best_tag


def check_update() -> dict:
    current = __version__
    found, error = _releases()
    if error:
        return error
    assert found is not None
    best_version, best_tag = _newest(found)
    if not best_version:
        return {"status": "completed", "summary": f"Сейчас {current}. Опубликованного выпуска не видно.", "current": current}
    current_key = version_key(current)
    if current_key and version_key(best_version) <= current_key:
        return {"status": "completed", "summary": f"У вас уже {current}.", "current": current, "seen": best_version}
    asset = asset_name(best_version)
    if asset:
        summary = f"Сейчас {current}. Есть {best_version}. Файл можно скачать и поставить вручную."
    else:
        summary = f"Сейчас {current}. Есть {best_version}. Для этой системы установщик не задан."
    return {
        "status": "completed",
        "summary": summary,
        "current": current,
        "seen": best_version,
        "tag": best_tag,
        "asset": asset,
        "can_download": bool(asset),
    }


def _lesson_running() -> bool:
    try:
        from uchenik.capture import status as capture_status

        return bool(capture_status().get("running"))
    except Exception:
        return False


def _keep_previous(ready: Path, previous: Path) -> None:
    if not ready.is_file() or ready.is_symlink():
        return
    previous.parent.mkdir(parents=True, exist_ok=True)
    if previous.exists() and not previous.is_symlink():
        previous.unlink()
    shutil.copy2(ready, previous)


def download_update() -> dict:
    found = check_update()
    current = str(found.get("current") or __version__)
    if _lesson_running():
        return {"status": "failed", "summary": "Идёт занятие. Обновление начнётся после него.", "current": current}
    if found.get("status") != "completed" or not found.get("can_download"):
        return found
    tag = str(found.get("tag") or "")
    asset = str(found.get("asset") or "")
    if not _TAG_RE.fullmatch(tag) or asset != asset_name(version_from_tag(tag)):
        return _invite(current)
    folder = data_dir() / "updates"
    if folder.is_symlink():
        return {"status": "failed", "summary": "Папка обновлений — ссылка, загрузка остановлена.", "current": current}
    staging = folder / "staging"
    ready_dir = folder / "ready"
    previous_dir = folder / "previous"
    staging.mkdir(parents=True, exist_ok=True)
    ready_dir.mkdir(parents=True, exist_ok=True)
    target = staging / asset
    sums = staging / "SHA256SUMS"
    signature = staging / "SHA256SUMS.sig"
    for path in (target, sums, signature):
        if path.is_symlink():
            return {"status": "failed", "summary": "Файл обновления — ссылка, загрузка остановлена.", "current": current}
    result = _run_gh(
        ["release", "download", tag, "--repo", UPDATE_REPOSITORY, "--pattern", asset, "--dir", str(staging), "--clobber"],
        timeout=120,
    )
    _run_gh(
        ["release", "download", tag, "--repo", UPDATE_REPOSITORY, "--pattern", "SHA256SUMS", "--dir", str(staging), "--clobber"],
        timeout=60,
    )
    _run_gh(
        ["release", "download", tag, "--repo", UPDATE_REPOSITORY, "--pattern", "SHA256SUMS.sig", "--dir", str(staging), "--clobber"],
        timeout=60,
    )
    if result is None or result.returncode != 0 or not target.is_file() or target.is_symlink() or target.stat().st_size <= 0:
        return _invite(current)
    try:
        target.resolve().relative_to(staging.resolve())
    except ValueError:
        return _invite(current)
    sums_text = sums.read_text(encoding="utf-8") if sums.is_file() and not sums.is_symlink() else ""
    sig_bytes = signature.read_bytes() if signature.is_file() and not signature.is_symlink() else None
    checked = verdict(target, asset, sums_text, sig_bytes)
    ready = ready_dir / asset
    if not checked["verified"]:
        if target.exists() and not target.is_symlink():
            target.unlink()
        return {
            "status": "failed",
            "summary": "Подпись или хеш выпуска не сошлись. Файл не сохранён и программа его не запускает.",
            "current": current,
            "verified": False,
            "hash_ok": checked["hash_ok"],
            "signature": checked["signature"],
            "ready_kept": ready.is_file(),
        }
    _keep_previous(ready, previous_dir / asset)
    if ready.exists() and not ready.is_symlink():
        ready.unlink()
    shutil.move(str(target), ready)
    return {
        "status": "completed",
        "summary": f"Проверенный файл сохранён: {ready.name}. Поставьте его сами. Программа его не запускает.",
        "current": current,
        "name": ready.name,
        "verified": True,
        "hash_ok": True,
        "signature": "ok",
    }
