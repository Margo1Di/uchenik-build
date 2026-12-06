"""Короткий процесс: скачать модель при необходимости и вернуть текст. Сам выходит."""

from __future__ import annotations

import json
import os
import shutil
import sys
import wave
from pathlib import Path

import numpy as np

from uchenik.voice.audio import VoiceError
from uchenik.voice.model import MODEL_FILES, ensure_model
from uchenik.voice.text import clean_transcript


def transcribe_cli(wav_path: str, out_path: str) -> int:
    try:
        text = recognize_wav(Path(wav_path))
        payload = {"ok": True, "text": text}
        code = 0
    except Exception as exc:  # noqa: BLE001 — наружу только короткая фраза
        payload = {"ok": False, "error": _public(exc)}
        code = 1
    Path(out_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return code


def _openable(path: Path) -> Path:
    try:
        str(path).encode("ascii")
        return path
    except UnicodeEncodeError:
        base = Path(os.environ.get("PUBLIC") or r"C:\Users\Public") / "Uchenik" / "tmp"
        base.mkdir(parents=True, exist_ok=True)
        dest = base / path.name
        shutil.copy2(path, dest)
        return dest


def recognize_wav(path: Path, factory=None) -> str:
    samples, rate = _read_wav(_openable(path))
    return recognize_samples(samples, rate, factory=factory)


def recognize_samples(samples, rate: int, factory=None) -> str:
    if factory is None:
        recognizer = _load_recognizer()
    else:
        recognizer = factory()
    stream = recognizer.create_stream()
    stream.accept_waveform(rate, samples)
    tail = np.zeros(int(0.66 * rate), dtype=np.float32)
    stream.accept_waveform(rate, tail)
    stream.input_finished()
    while recognizer.is_ready(stream):
        recognizer.decode_stream(stream)
    result = recognizer.get_result(stream)
    text = result if isinstance(result, str) else getattr(result, "text", "")
    return clean_transcript(text)


def _load_recognizer():
    import sherpa_onnx

    folder = ensure_model()
    files = {name: str(folder / name) for name in MODEL_FILES}
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=files["tokens.txt"],
        encoder=files["encoder.int8.onnx"],
        decoder=files["decoder.onnx"],
        joiner=files["joiner.int8.onnx"],
        num_threads=2,
        provider="cpu",
        sample_rate=16000,
        feature_dim=80,
        decoding_method="greedy_search",
        modeling_unit="bpe",
        bpe_vocab=files["bpe.model"],
    )


def _read_wav(path: Path):
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    return samples, rate


def _public(exc: BaseException) -> str:
    text = " ".join(str(exc).split())
    if not text or "/" in text or "\\" in text or len(text) > 180:
        text = exc.__class__.__name__
    return f"Не удалось распознать речь: {text}"[:220]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if len(args) != 2:
        raise SystemExit(2)
    raise SystemExit(transcribe_cli(args[0], args[1]))


if __name__ == "__main__":
    main()
