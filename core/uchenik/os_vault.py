"""Ключ поставщика только в хранилище операционной системы.

Windows — Credential Manager, macOS — связка ключей.
В файл ключ не пишется. На Linux хранилища ОС нет: в проверках
используется память процесса, тоже не файл.
"""

from __future__ import annotations

import sys

from uchenik.paths import data_dir

SERVICE = "uchenik.provider"


class VaultError(ValueError):
    pass


class MemoryVault:
    """Память процесса, отдельно для каждой папки данных. В поставке Windows и macOS не используется."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], str] = {}

    def set(self, account: str, secret: str) -> None:
        self._items[(str(data_dir()), account)] = secret

    def get(self, account: str) -> str | None:
        return self._items.get((str(data_dir()), account))

    def delete(self, account: str) -> None:
        self._items.pop((str(data_dir()), account), None)


class OsKeyringVault:
    """Явный backend keyring. Общий keyring не берём: он может молча выбрать файл."""

    def __init__(self) -> None:
        import keyring

        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring

            self._ring = WinVaultKeyring()
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring

            self._ring = Keyring()
        else:
            raise VaultError("На этой системе нет связки ключей. В файл секрет не записан.")
        self._keyring = keyring

    def set(self, account: str, secret: str) -> None:
        try:
            self._ring.set_password(SERVICE, account, secret)
        except Exception as exc:
            raise VaultError("Системное хранилище не приняло ключ. В файл он не записан.") from exc

    def get(self, account: str) -> str | None:
        try:
            return self._ring.get_password(SERVICE, account)
        except Exception as exc:
            raise VaultError("Системное хранилище не открылось.") from exc

    def delete(self, account: str) -> None:
        try:
            self._ring.delete_password(SERVICE, account)
        except Exception:
            return


_vault: MemoryVault | OsKeyringVault | None = None


def _under_test() -> bool:
    return "unittest" in sys.modules


def vault() -> MemoryVault | OsKeyringVault:
    global _vault
    if _vault is not None:
        return _vault
    choice = __import__("os").environ.get("UCHENIK_VAULT", "").strip()
    if choice == "memory" or (choice != "os" and _under_test()):
        _vault = MemoryVault()
    elif sys.platform in {"win32", "darwin"}:
        _vault = OsKeyringVault()
    else:
        _vault = MemoryVault()
    return _vault


def use_vault(store: MemoryVault | OsKeyringVault) -> None:
    global _vault
    _vault = store
