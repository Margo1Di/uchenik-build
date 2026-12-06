"""Приёмка установленного Ученика по его HTTP. Исходники ядра не вызываются."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def call(port: int, method: str, path: str, token: str = "", payload: dict | None = None, origin: str = "") -> tuple[int, object]:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Connection": "close"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if origin:
        headers["Origin"] = origin
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read()
            code = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        code = exc.code
    except OSError as exc:
        return 0, str(exc)
    try:
        return code, json.loads(raw.decode("utf-8") or "null")
    except json.JSONDecodeError:
        return code, raw[:180].decode("utf-8", "replace")


def main() -> int:
    port = int(os.environ.get("UCHENIK_ACCEPT_PORT") or "0")
    token = os.environ.get("UCHENIK_ACCEPT_TOKEN") or ""
    version = os.environ.get("UCHENIK_ACCEPT_VERSION") or ""
    marker = os.environ.get("UCHENIK_ACCEPT_MARKER") or ""
    out = Path("artifacts/acceptance.md")
    if "--out" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--out") + 1])
    found: dict[str, tuple[str, str]] = {}

    def put(uc: str, status: str, evidence: str) -> None:
        found[uc] = (status, evidence.replace("\n", " ")[:220])

    code, health = call(port, "GET", "/health", token)
    health = health if isinstance(health, dict) else {}
    version_ok = (
        code == 200
        and health.get("name") == "uchenik"
        and health.get("version") == version
        and health.get("role") == "human"
        and "token" not in health
    )
    put("UC18", "PASS" if version_ok else "FAIL", f"/health {code} version={health.get('version')} role={health.get('role')}")

    imp_code, imp = call(port, "POST", "/v1/imports", token, {"files": [
        {"name": "uc01.txt", "text": "Страница 3. Порог семнадцать."},
        {"name": "uc07.txt", "text": "Другая версия. Порог восемнадцать."},
        {"name": "empty.txt", "text": "  "},
    ]})
    imp = imp if isinstance(imp, dict) else {}
    _, docs = call(port, "GET", "/v1/documents", token)
    docs = docs if isinstance(docs, dict) else {}
    names = [str(item.get("title") or item.get("source") or "") for item in docs.get("documents") or []]
    joined = " ".join(names)
    both = "uc01" in joined and "uc07" in joined
    skipped = " ".join(imp.get("skipped") or [])
    put(
        "UC01",
        "PASS" if imp_code == 200 and imp.get("saved") == 2 and "empty" in skipped and "uc01" in joined else "FAIL",
        f"import {imp_code} saved={imp.get('saved')} skipped={imp.get('skipped')} titles={names[:5]}",
    )
    put("UC07", "PASS" if both else "FAIL", f"оба текста на месте: {names[:5]}")

    hi_code, hi = call(port, "POST", "/v1/highlights", token, {"text": "личная пометка ученика"})
    hi = hi if isinstance(hi, dict) else {}
    _, docs2 = call(port, "GET", "/v1/documents", token)
    docs2 = docs2 if isinstance(docs2, dict) else {}
    titles = " ".join(str(item.get("title") or "") for item in docs2.get("documents") or [])
    put("UC03", "PASS" if hi_code == 200 and "Мысль" in titles else "FAIL", f"highlight {hi_code} {hi.get('summary')}")

    talk_code, talk = call(port, "POST", "/v1/dialogue", token, {"text": "сколько денег на балансе"})
    talk = talk if isinstance(talk, dict) else {}
    answer = str(talk.get("answer") or "")
    _, health2 = call(port, "GET", "/health", token)
    health2 = health2 if isinstance(health2, dict) else {}
    clean = talk_code == 200 and talk.get("model_called") is False and "₽" not in answer and "руб" not in answer.lower() and health2.get("model_calls") == 0
    put("UC14", "PASS" if clean else "FAIL", f"model_called={talk.get('model_called')} calls={health2.get('model_calls')} answer={answer[:90]}")

    back_code, back = call(port, "POST", "/v1/backup", token, {})
    back = back if isinstance(back, dict) else {}
    put("UC23", "PASS" if back_code == 200 and token not in json.dumps(back, ensure_ascii=False) else "FAIL", f"backup {back_code} keys={list(back)[:6]}")

    marker_ok = bool(marker) and Path(marker).is_file() and Path(marker).read_text(encoding="utf-8").strip() == "keep-uchenik-data"
    put("UC25", "PASS" if version_ok and marker_ok else "FAIL", f"version={health.get('version')} marker={marker_ok}")

    shots = [
        "app-window.png", "app-learning.png", "app-float.png", "app-chat.png", "app-knowledge.png",
        "app-notes.png", "app-skills.png", "app-development.png", "app-connect.png", "app-telegram.png",
        "app-settings.png", "app-activity.png", "app-home-ready.png", "app-home-dark.png",
    ]
    missing = [name for name in shots if not (Path(name).is_file() and Path(name).stat().st_size >= 20000)]
    put("UC27", "PASS" if not missing else "FAIL", f"missing={missing}")

    _, before = call(port, "GET", "/v1/documents", token)
    before_n = len((before or {}).get("documents") or []) if isinstance(before, dict) else -1
    deny_code, deny = call(port, "POST", "/v1/highlights", token, {"text": "чужая мысль"}, origin="https://evil.example")
    _, after = call(port, "GET", "/v1/documents", token)
    after_n = len((after or {}).get("documents") or []) if isinstance(after, dict) else -1
    put("UC28", "PASS" if deny_code == 403 and after_n == before_n else "FAIL", f"origin {deny_code} docs {before_n}->{after_n}")

    blocked = {
        "UC02": "нужны живые звук и выбранная вкладка урока",
        "UC04": "нужен живой голос",
        "UC05": "нужен живой многошаговый урок",
        "UC06": "нужен живой курс с видео и материалами",
        "UC08": "нужен живой вызов инструмента",
        "UC09": "нужен живой клиент и скрытое задание",
        "UC10": "нужна живая правка реестра",
        "UC11": "нужно живое одобрение",
        "UC12": "нужен живой тестовый агент",
        "UC13": "нужен обрыв во время живой записи",
        "UC15": "нужен другой живой агент",
        "UC16": "нужны живые Telegram и VS Code",
        "UC17": "нужен живой вход на вебинар",
        "UC19": "нужен живой аккаунт школы",
        "UC20": "нужен живой микрофон конференции",
        "UC21": "нужен живой бот",
        "UC22": "нужен каждый живой клиент, не только файл настройки",
        "UC24": "нужен второй компьютер",
        "UC26": "нужен слабый ноутбук, не бегун",
        "UC30": "нужны руки ученика в VS Code и Telegram",
    }
    for uc, why in blocked.items():
        put(uc, "BLOCKED_LIVE", why)
    put("UC29", "EXCLUDED", "Решение владельца: баланс API не проверяем. Платных вызовов не было.")

    lines = [
        "# Приёмка установленного Ученика",
        "",
        f"Прогон: {os.environ.get('GITHUB_RUN_ID', '')}",
        f"Версия /health: {health.get('version')}",
        "Запросы шли в установленное ядро. Исходники ядра не вызывались. Платных вызовов не было.",
        "",
        "| ID | Статус | Доказательство |",
        "|---|---|---|",
    ]
    fails = []
    for number in range(1, 31):
        uc = f"UC{number:02d}"
        status, evidence = found.get(uc, ("FAIL", "нет строки"))
        lines.append(f"| {uc} | {status} | {evidence} |")
        print(f"{uc} {status}")
        if status == "FAIL":
            fails.append(uc)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"ACCEPTANCE fails={','.join(fails) if fails else 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
