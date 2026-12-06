"""Думать через подписку Claude Code или Codex, если они уже стоят. Иначе — свой ключ."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from uchenik.winquiet import run as quiet_run


def find_claude() -> str:
    return _find("claude", "anthropic.claude-code-*", ("**/claude.exe", "**/claude", "resources/**/claude.exe", "resources/**/claude"))


def find_codex() -> str:
    return _find("codex", "openai.chatgpt-*", ("**/codex.exe", "**/codex", "bin/**/codex.exe", "bin/**/codex"))


def route_label() -> str:
    if find_claude():
        return "подписку Claude Code"
    if find_codex():
        return "подписку Codex"
    from uchenik.settings import read_key

    if read_key():
        return "свой ключ"
    return "пока не выбрано"


def check_route() -> dict:
    label = route_label()
    return {"status": "completed", "summary": f"Думает через: {label}.", "label": label}


def complete_user(prompt: str) -> str:
    text = " ".join((prompt or "").split())
    if not text:
        return ""
    for exe, args in ((find_claude(), ["-p"]), (find_codex(), ["exec"])):
        if not exe:
            continue
        heard = _run(exe, args, text[:8000])
        if heard:
            return heard
    from uchenik.dialogue import openai_complete
    from uchenik.settings import load_public, read_key

    public = load_public()
    key = read_key()
    base = str(public.get("base_url") or "").strip()
    model = str(public.get("model") or "").strip()
    if not (key and base and model):
        raise RuntimeError("no-key")
    return openai_complete(base, key, model, [{"role": "user", "content": text}])


def _find(name: str, extension_glob: str, patterns: tuple[str, ...]) -> str:
    found = shutil.which(name)
    if found:
        return found
    root = Path.home() / ".vscode" / "extensions"
    if not root.is_dir():
        return ""
    try:
        folders = list(root.glob(extension_glob))
    except OSError:
        return ""
    for folder in folders:
        for pattern in patterns:
            try:
                matches = list(folder.glob(pattern))
            except OSError:
                continue
            for path in matches:
                if path.is_file() and not path.is_symlink():
                    return str(path)
    return ""


def _run(exe: str, args: list[str], prompt: str, timeout: int = 45) -> str:
    try:
        result = quiet_run(
            [exe, *args],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
            env={**os.environ, "NO_PROXY": "*"},
        )
    except (TimeoutError, subprocess.TimeoutExpired) as exc:
        from uchenik.provider_errors import explain

        raise explain(exc) from None
    except OSError:
        return ""
    if result.returncode != 0:
        return ""
    return " ".join((result.stdout or "").split())[:4000]
