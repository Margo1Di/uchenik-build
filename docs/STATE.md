# Состояние приёмки

Живых приёмок (LIVE_PASS) в этой зоне нет: ноутбука владелицы здесь нет, платные вызовы моделей запрещены.
CI и локальные автотесты — это SYNTHETIC_PASS.

## Зона: подключение и MCP (fix/connect-mcp)

| ID | Статус | Доказательство |
|---|---|---|
| R12, часть про запись настроек | SYNTHETIC_PASS | Перед записью показывается точная правка, без секретов из файла. Пишем только после подтверждения. Резерв и откат всех файлов карточки. `~/.claude/CLAUDE.md`, `~/AGENTS.md`, `~/.codex/AGENTS.md`, `~/.kimi-code/AGENTS.md` не меняются. Повторные ключи `C:/` и `c:/` в `~/.claude.json` сохраняются. `core/tests/test_connect.py` |
| R17 | SYNTHETIC_PASS | Десять методов контракта, имена `[A-Za-z0-9_-]`. Мост stdio не открывает базу: задача появляется в базе запущенного ядра. `core/tests/test_mcp_stdio.py`, `probes/check-mcp-bridge.py` |
| T06 | SYNTHETIC_PASS | `GET /v1/connect` и `GET /v1/integrations` отдают список карточек. `test_connect` |
| T07 | SYNTHETIC_PASS | `POST` без подтверждения возвращает проект правки и ничего не пишет. Подтверждение пишет. Устаревшая правка отклоняется. `test_connect` |
| M01 | SYNTHETIC_PASS | `uchenik_status` через мост возвращает имя, версию и `core: running` работающего ядра. Сверка версии окна — зона ядра |
| UC15 | SYNTHETIC_PASS | Поиск через мост читает фрагмент с названием из базы ядра, не из своей. Чтение записи с источником есть в `uchenik_read`. Чужой профиль — зона защиты API |
| UC22 | SYNTHETIC_PASS | Карточки пишут штатные файлы. Навык говорит, когда звать Ученика и когда не звать. Живая фраза в каждом клиенте на ноутбуке не прогонялась: для неё нужен вызов модели |
| P-04 | SYNTHETIC_PASS | Локально `claude mcp list` и `claude mcp get uchenik` показали `Connected`, `codex mcp list` показал `uchenik`. Вызов `uchenik_submit_task` через мост вернул `queued`. На ноутбуке владелицы не проверялось |
| BUILD-10, часть MCP | SYNTHETIC_PASS | Те же тесты, что R17. Привязка бота в окне — другая зона |
| A12 | SYNTHETIC_PASS | Список клиентов и отрицательная инструкция в навыке. Живой отрицательный маршрут моделью не запускался |
| G5 | SYNTHETIC_PASS | Пути сверены с документацией. ChatGPT подключает Codex, в том числе Codex внутри программы, не обычный чат. Cherry открывает `cherrystudio://mcp/install`, человек жмёт Install |
| CLIENT-VSC | SYNTHETIC_PASS | VS Code `mcp.json` (`servers`), Claude Code, Codex, Kimi. Живой вызов на её машине — нет |
| CLIENT-DESKTOP | SYNTHETIC_PASS | Файлы Cursor, Claude Desktop, Windsurf (оба documented пути), LM Studio, Jan (`active`), Zed (строка `command`, на Windows `%APPDATA%\Zed`). Комментарии Zed не переписываем. Установленных десктопных программ в этой среде нет |
