"""Маленькая русская модель. В установщик не входит, скачивается один раз.

sherpa-onnx: колёса есть для Windows, macOS arm64 и macOS Intel, библиотека около 15 МБ.
Модель streaming zipformer int8 — около 23 МБ, на слабом процессоре успевает за короткой фразой.
Системное распознавание не берём: русского пакета часто нет, на Intel Mac оно ненадёжно.
Vosk не публикует колёса macOS. Whisper в маленьком размере хуже по-русски и тяжелее.
"""

from __future__ import annotations

import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from uchenik.paths import data_dir
from uchenik.voice.audio import VoiceError

MODEL_NAME = "sherpa-onnx-streaming-zipformer-small-ru-vosk-int8-2025-08-16"
MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    + MODEL_NAME
    + ".tar.bz2"
)
MODEL_SHA256 = "6ba68a01ff3c5445aaf2d61e9b97b026f1149dcc9049d11af3f44f55176341d8"
MODEL_FILES = ("tokens.txt", "encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "bpe.model")
MODEL_HINT = "около 23 МБ"
MAX_ARCHIVE_BYTES = 40_000_000
MAX_MEMBER_BYTES = 40_000_000
MAX_EXTRACT_BYTES = 80_000_000


def model_root() -> Path:
    return data_dir() / "models"


def model_dir() -> Path:
    return model_root() / MODEL_NAME


def model_ready() -> bool:
    folder = model_dir()
    marker = model_root() / f"{MODEL_NAME}.sha256"
    if not marker.is_file():
        return False
    try:
        stamp = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return stamp == MODEL_SHA256 and all((folder / name).is_file() for name in MODEL_FILES)


def ensure_model(*, fetch=None, url: str = MODEL_URL, digest: str = MODEL_SHA256) -> Path:
    if digest == MODEL_SHA256 and model_ready():
        return model_dir()
    _check_url(url)
    payload = (fetch or _download)(url)
    if not isinstance(payload, (bytes, bytearray)):
        raise VoiceError("Не удалось скачать распознавание речи.")
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise VoiceError("Файл распознавания слишком большой. Попробуйте ещё раз позже.")
    found = hashlib.sha256(payload).hexdigest()
    if found != digest:
        raise VoiceError("Файл распознавания скачался с ошибкой. Попробуйте ещё раз.")
    folder = model_dir()
    if folder.exists():
        _clear_dir(folder)
    extract_model(bytes(payload), folder)
    if not all((folder / name).is_file() for name in MODEL_FILES):
        _clear_dir(folder)
        raise VoiceError("В скачанном распознавании не хватает файлов. Попробуйте ещё раз.")
    marker = model_root() / f"{MODEL_NAME}.sha256"
    marker.write_text(digest + "\n", encoding="utf-8")
    return folder


def extract_model(payload: bytes, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    try:
        archive = tarfile.open(fileobj=io.BytesIO(payload), mode="r:*")
    except tarfile.TarError as exc:
        raise VoiceError("Файл распознавания скачался с ошибкой. Попробуйте ещё раз.") from exc
    total = 0
    with archive:
        members = []
        for member in archive.getmembers():
            if member.issym() or member.islnk() or member.isdev():
                raise VoiceError("Файл распознавания скачался с ошибкой. Попробуйте ещё раз.")
            relative = _safe_relative(member.name)
            if relative is None:
                raise VoiceError("Файл распознавания скачался с ошибкой. Попробуйте ещё раз.")
            if member.isdir():
                continue
            if not member.isfile():
                raise VoiceError("Файл распознавания скачался с ошибкой. Попробуйте ещё раз.")
            if member.size > MAX_MEMBER_BYTES or member.size < 0:
                raise VoiceError("Файл распознавания слишком большой. Попробуйте ещё раз позже.")
            total += member.size
            if total > MAX_EXTRACT_BYTES:
                raise VoiceError("Файл распознавания слишком большой. Попробуйте ещё раз позже.")
            member.name = relative.as_posix()
            members.append(member)
        kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        archive.extractall(folder, members=members, **kwargs)


def _safe_relative(name: str) -> Path | None:
    pure = Path(name)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    parts = [part for part in pure.parts if part not in {"", "."}]
    if not parts:
        return None
    if parts[0] == MODEL_NAME:
        parts = parts[1:]
    if not parts or ".." in parts:
        return None
    return Path(*parts)


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "https" and host:
        return
    if parts.scheme == "http" and host in {"127.0.0.1", "localhost"}:
        return
    raise VoiceError("Не удалось скачать распознавание речи.")


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "UchenikVoice/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            chunks = []
            total = 0
            while True:
                chunk = response.read(1 << 16)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES:
                    raise VoiceError("Файл распознавания слишком большой. Попробуйте ещё раз позже.")
                chunks.append(chunk)
    except VoiceError:
        raise
    except Exception as exc:
        raise VoiceError("Не удалось скачать распознавание речи. Напишите текстом, это работает сразу.") from exc
    return b"".join(chunks)


def _clear_dir(folder: Path) -> None:
    if not folder.exists():
        return
    for path in sorted(folder.rglob("*"), reverse=True):
        if path.is_file() or path.is_symlink():
            path.unlink()
        elif path.is_dir():
            path.rmdir()
    if folder.exists():
        folder.rmdir()
