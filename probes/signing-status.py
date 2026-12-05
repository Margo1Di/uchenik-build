"""Пишет, заданы ли переменные подписи. Значения не выводит и ничего не покупает."""

from __future__ import annotations

import json
import os
import sys

_MAC_SIGN = ("APPLE_CERTIFICATE", "APPLE_CERTIFICATE_PASSWORD", "APPLE_SIGNING_IDENTITY")
_MAC_NOTARY = ("APPLE_ID", "APPLE_PASSWORD", "APPLE_TEAM_ID")
_WINDOWS = ("WINDOWS_CERTIFICATE", "WINDOWS_CERTIFICATE_PASSWORD")


def _present(name: str) -> bool:
    return bool(os.environ.get(name, "").strip())


def status() -> dict:
    return {
        "purchased": False,
        "note": "Сертификат не покупается. Пока переменные пустые, сборка без подписи.",
        "macos_signing_ready": all(_present(name) for name in _MAC_SIGN),
        "macos_notarization_ready": all(_present(name) for name in _MAC_NOTARY),
        "windows_signing_ready": all(_present(name) for name in _WINDOWS),
    }


def main() -> None:
    json.dump(status(), sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
