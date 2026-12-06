# Карта требований

Зоны пишут свои разделы. Чужие строки не закрываются. SYNTHETIC_PASS — код и автотест, не живая приёмка.

## Зона подключения

База: `public-export` после #5–#9. Здесь пункты ветки `fix/connect-3`.

| ID | Статус | Доказательство | Не переделывалось |
|---|---|---|---|
| T07 | SYNTHETIC_PASS | Уже закрыт #7: показ правки, запись только после подтверждения, откат всех файлов. `core/tests/test_connect.py`. Контракт записи не менялся | Да |
| P-04 | SYNTHETIC_PASS | `probes/check-mcp-clients.py` на Linux, Windows и macOS: каждая карточка пишет свой штатный файл (на Windows — `%APPDATA%`, на Mac — `~/Library` и `~/.cursor`), команда из этого файла отвечает `uchenik_status`, затем один `task_id` читается из каждой карточки. `claude mcp list` и `codex mcp list` видят uchenik. Шаг CI `connect-windows` / `connect-macos` | Нет |
| CLIENT-VSC | SYNTHETIC_PASS | Та же проба: VS Code `mcp.json`, Claude Code `~/.claude.json`, Codex `config.toml`, Kimi `mcp.json`. Кнопка есть, если программа стоит в Program Files, даже когда папки настроек ещё нет: `test_windows_program_files_writes_the_official_config` | Нет |
| CLIENT-DESKTOP | SYNTHETIC_PASS | Та же проба и тот же тест установки: Cursor, Claude Desktop, ChatGPT/Codex, Windsurf, LM Studio, Jan, Zed, Cherry. Cherry по-прежнему открывает `cherrystudio://mcp/install`; включить сервер ссылкой нельзя | Нет |
| UC30, часть подключения | SYNTHETIC_PASS | Проба печатает `same_task`: один `task_id` из `uchenik_submit_task` виден через `uchenik_task_status` у каждой карточки. Полный урок (кабинет, Telegram, живой ученик) этой веткой не делается | Частично: урок целиком вне зоны |

## Зона интерфейса

Ветка `fix/ui-2`.

| ID | Статус | Доказательство |
|---|---|---|
| UC27 | SYNTHETIC_PASS | `core/tests/test_passport_ui.py`: 8 разделов, 1024×640, 125/150 %, обе темы, липкие «Назад/Дальше». Снимок окна Windows в CI не менялся. |
| F02 | SYNTHETIC_PASS | Отдельное окно 320 px, сетка «Сохранить мысль / Тихий режим» и «Пауза / Стоп». Тот же тест, `sameRow`. |
| F03 | SYNTHETIC_PASS | Индикаторы читают `GET /v1/webinar`. |
| N03, N04 | SYNTHETIC_PASS | Заметка правится и удаляется с подтверждением, `test_note_roundtrip_edit_bind_delete`. |
| H02 | SYNTHETIC_PASS | «Выбрать» отправляет файлы в `POST /v1/imports`. |
| H03 | SYNTHETIC_PASS | «Поручить» открывает системный диалог папки и импортирует её. |
| H01 | OPEN | «Подключиться» запускает существующий захват. `GET /v1/capture/sources` в ядре нет, выбор окна не выдумывается. |
| H04 | OPEN | «Продолжить» открывает обучение. `POST /v1/tasks/{id}/resume` ядро не отдаёт. |
| A01 | SYNTHETIC_PASS | Экран «Деятельность» читает `GET /v1/activity`. |
| A02–A05 | OPEN | Список задач показывает состояние и номер. Карточка и отмена вызывают `/v1/tasks/{id}` и `/cancel`; пока ядро отвечает ошибкой, она показывается как есть. Потока событий нет. |
| C03 | OPEN | Отдельных контекстов диалога в ядре нет. |
| L02, L06, L09–L11, L13, L18 | OPEN | Контракт в `docs/LEARNING-API.md`. Экран «После обучения» вызывает его. Ручек курса на этой ветке нет: ответ ядра показывается без подмены. |
| P06, P07 | SYNTHETIC_PASS | «Развитие» уже шлёт `POST /v1/human-approval/challenge` и `confirm`. Итог обучения шлёт challenge в Telegram и не подтверждает запись из окна. |
| T17 | SYNTHETIC_PASS | «Проверить устройство» читает `GET /health`. |
| T19 | OPEN | «Проверить уведомление» вызывает `POST /v1/notifications/test`. Ручки нет, ошибка честная. |
| Обращение | SYNTHETIC_PASS | `core/tests/test_address.py` не пускает «вы/вас/ваш» и формы «нажмите/откройте» в строках для ученика. |

## Зона ядра

База после #5–#8. Статус SYNTHETIC_PASS — автотест на этой машине. LIVE_PASS нет.

| ID | Статус | Доказательство | Не переделывалось |
|---|---|---|---|
| UC23, A23, T10 | SYNTHETIC_PASS | `core/tests/test_backup.py`: sqlite backup, манифест, integrity, отдельный экземпляр | Да, закрыто #8 |
| UC25 | SYNTHETIC_PASS | `test_core_security.py` откат миграции; `test_updates.py` и фикстура minisign: без подписи файл не остаётся, с подписью хеш сходится. Данные в базе переживают миграцию | Подпись доведена ключом в поставке |
| UC28 | SYNTHETIC_PASS | `test_core_security.py`: Origin, секрет, Content-Type, произвольный путь, команда не создаёт файл | Да, закрыто #8, тест дополнен |
| A15, UC13 | SYNTHETIC_PASS | `recover_tasks` и `claim_lease`: повтор аренды не берётся, контрольная точка не выполняется второй раз, перезапуск пишет пропуск захвата | Аренда была в #8, восстановление после убийства добавлено |
| F2 | SYNTHETIC_PASS | `docs/contracts/states.md` | — |
| T14 | SYNTHETIC_PASS | `uchenik.autostart`: включение и выключение в отдельной папке, по умолчанию выключено | — |
| G7 | SYNTHETIC_PASS | `python -m uchenik --profile` против порога 450 МиБ и 10 с. Тот же замер в CI на Windows и Mac | Занятие с ASR на ноутбуке не измерялось |
| T03 | SYNTHETIC_PASS | Память хранилища только при `UCHENIK_VAULT=memory` и не в frozen-программе | Детектор unittest убран |
| T13 | SYNTHETIC_PASS | Открытый ключ `core/uchenik/update_public.key`. Секрет сборки `UPDATE_SIGNING_KEY`. Подпись считает cryptography, программа minisign в CI не ставится | Приватный ключ не в репозитории |
