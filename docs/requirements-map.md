# Карта требований — зона подключения

База: `public-export` после #5–#8. Здесь только пункты ветки `fix/connect-2`. Чужие зоны не закрываются.

Статус SYNTHETIC_PASS — код и автотест. LIVE_PASS нет.

| ID | Статус | Доказательство | Не переделывалось |
|---|---|---|---|
| T07 | SYNTHETIC_PASS | Уже закрыт #7: показ правки, запись только после подтверждения, откат всех файлов. `core/tests/test_connect.py` (`test_prepare_does_not_write_and_stale_confirm_is_refused`, `test_vscode_backup_and_undo_keep_other_servers`). Контракт записи в этой ветке не менялся | Да |
| P-04 | SYNTHETIC_PASS | `probes/check-mcp-clients.py`: Claude Code, Codex, Kimi, Cursor, Claude Desktop, ChatGPT/Codex, VS Code и остальные карточки. Команда из файла клиента отвечает `uchenik_status`. `claude mcp list` и `codex mcp list` видят uchenik. Шаг CI `connect-windows` / `connect-macos` | Нет, добавлена трасса по клиентам |
| CLIENT-VSC | SYNTHETIC_PASS | Та же проба: VS Code `mcp.json`, Claude Code, Codex, Kimi | Нет |
| CLIENT-DESKTOP | SYNTHETIC_PASS | Та же проба: Cursor, Claude Desktop, ChatGPT/Codex, Windsurf, LM Studio, Jan, Zed, Cherry | Нет |
| UC30, часть подключения | SYNTHETIC_PASS | Вызов `uchenik_status` из настроек VS Code и десктопных клиентов. Полный урок (кабинет, Telegram, живой ученик) этой веткой не делается | Частично |
