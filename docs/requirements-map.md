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
| UC30, часть подключения | SYNTHETIC_PASS | `test_uc30_vscode_lesson_steps_without_a_hand_edit`: кнопка пишет `mcp.json` на Windows и Mac, файла заранее нет. Проба печатает `LESSON` 1–3. Живой ученик не проводился | Урок целиком вне зоны |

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
| H01 | SYNTHETIC_PASS | Список окон — только ответ системы, `test_sources_are_only_what_the_system_returned`. Выбор этого окна и отказ чужому PNG: `test_foreign_png_is_dropped_and_pause_does_not_grab`. |
| H04 | SYNTHETIC_PASS | «Продолжить» читает карточку и шлёт `POST /v1/tasks/{id}/resume`. Ядро: `test_task_card_cancel_and_resume_use_the_version`. |
| A01 | SYNTHETIC_PASS | Экран «Деятельность» читает `GET /v1/activity`. |
| A02–A05 | SYNTHETIC_PASS | Деятельность открывает карточку и результат, отмена шлёт `/cancel`, поток — WebSocket `/v1/events`. Ядро: `test_task_card_cancel_and_resume_use_the_version`, `test_stream_replays_after_the_cursor_and_keeps_the_next_event`. |
| C03 | SYNTHETIC_PASS | «Новый разговор» шлёт `POST /v1/contexts`. Ядро: `test_creating_a_context_is_one_event_and_a_repeat_does_not_make_another`. |
| L02, L06, L18 | SYNTHETIC_PASS | `POST /v1/sources`, `POST /v1/learning-plans`, `GET /v1/lessons/{id}/coverage` отвечают данными, не ошибкой. `test_rights_plan_and_coverage_over_http` |
| L09, L10, L11, L13 | SYNTHETIC_PASS | `POST /v1/schedules`, `PATCH /v1/schedules/{id}`, `POST /v1/schedules/{id}/cancel`, `POST /v1/sessions/{id}/preflight`. Нет школы — отказ. Потоки не идут — `CAPTURE_GAP`, не выдуманный успех. `test_schedule_and_preflight_answer` |
| P06, P07 | SYNTHETIC_PASS | «Развитие» уже шлёт `POST /v1/human-approval/challenge` и `confirm`. Итог обучения шлёт challenge в Telegram и не подтверждает запись из окна. |
| T17 | SYNTHETIC_PASS | «Проверить устройство» читает `GET /health`. |
| T19 | SYNTHETIC_PASS | «Проверить уведомление» шлёт `POST /v1/notifications/test`. На Windows и Mac вызывается система. `test_windows_and_mac_notifications_call_the_system` |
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
| A02, A03, A04, H04 | SYNTHETIC_PASS | `GET /v1/tasks/{id}`, `GET /v1/tasks/{id}/result`, `POST /v1/tasks/{id}/cancel`, `POST /v1/tasks/{id}/resume`. Чужая версия даёт CONFLICT и не меняет задачу. `core/tests/test_task_http.py` | — |
| A05 | SYNTHETIC_PASS | `WS /v1/events`: тот же секрет и Origin, повтор с `after_sequence` не теряет событие, дырка в номерах помечена. Кадры считает wsproto. `core/tests/test_events.py` | — |
| C03 | SYNTHETIC_PASS | `POST /v1/contexts`: один ключ повтора — один контекст, путь даёт SOURCE_FORBIDDEN, событие `context.created` видно в потоке. Тот же тест | — |
| T19 | SYNTHETIC_PASS | Канал `window` пишет событие. На Windows и Mac команда системы: `test_windows_and_mac_notifications_call_the_system`. Сбой команды — TOOL_UNAVAILABLE | — |
| H01 | SYNTHETIC_PASS | `GET /v1/capture/sources`. `test_sources_are_only_what_the_system_returned` | — |
| UC14 | SYNTHETIC_PASS | 401, 429, 503 и таймаут без ключа в тексте. `test_model_errors_stay_plain_and_hide_the_key` | Платный вызов не делался |
| UC24 | SYNTHETIC_PASS | Экспорт, импорт в другой каталог, целостность. `test_transfer_checks_integrity_before_the_other_instance` | — |
| UC26 | SYNTHETIC_PASS | `python -m uchenik --session` против 1800 МиБ, рядом с `--profile` в CI. `test_session_sample_stays_under_the_active_goal` | Живое длинное занятие с ASR не снималось |

## Зона обучения

Ветка `fix/learning-2`. База — свежий `public-export` после зелёной песочницы в прогоне 47673748061. LIVE_PASS нет. Чужие строки выше не переписывались.

| ID | Статус | Доказательство | Не переделывалось |
|---|---|---|---|
| R07, BUILD-07, S03 | SYNTHETIC_PASS | Рубрика из текста метода, без карточек A–D. Нет двух полей — проверка не стартует и модель не зовётся. `core/tests/test_practice_jail.py`, `test_learning2.py` | Песочница уже была |
| UC08, A09 | SYNTHETIC_PASS | Артефакт в изоляции, ошибка и повтор, скрытая вариация, чужой файл и сеть не проходят. Запечатанный набор проверяющего в репозитории нет — живая приёмка BLOCKED | Да, #6 и песочница |
| R11, UC10, BUILD-08, A19 | SYNTHETIC_PASS | Реестр, точный diff и sha256, новый агент вызывается чтением файла с диска. `test_agents.py`, `invoke_file` в `test_learning2.py` | Реестр был, вызов файла добавлен |
| R12, UC12, A11 | SYNTHETIC_PASS | Кнопка Telegram, тестовый агент, откат байт в байт, отзыв одобрения до записи. Повтор сокета не пишет. `test_phone_grant.py`, `test_revoked_approval_does_not_write` | Цепочка была, отзыв добавлен |
| UC05 | SYNTHETIC_PASS | Действие только с кадра не становится шагом. Неразобранный кадр и пропуск помечены. `test_screen_action_is_not_invented` | — |
| UC17, A20 | SYNTHETIC_PASS логики; живой вход BLOCKED | Пояс IANA, дыра и двойное время перевода, одно пересечение не ставится, второй вход закрыт, пропуск после конца, отказ в допуске. `test_schedule_handles_dst_overlap_miss_and_one_entry` | — |
| A07, R16 | SYNTHETIC_PASS | Без права read уроки не открываются. Неизвестный, закрытый и не покрытый урок не дают completed. `test_coursebook.py` | Да |
| TG-A3, SOURCE-TG-GROUP | SYNTHETIC_PASS логики; живая группа BLOCKED | Группа отдельно от канала. Личный чат, бот и группа без разрешения участников не читаются. Оригиналы Штирлица не менялись. `test_telegram.py` | Каналы уже были |
| G4 | BLOCKED без папки схем; чтение SYNTHETIC_PASS | Имена берутся из json, `brain_health` не выдумывается, файлы не пишутся. Нет `UCHENIK_BRAIN_SCHEMAS` — Ученик работает сам. `test_brain_is_read_and_not_invented` | — |
| A25 | SYNTHETIC_PASS | Журнал: последняя попытка, та же причина в третий раз BLOCKED, закрытие только с доказательством. `test_ledger_stops_the_same_reason_and_needs_evidence` | — |

### UC01–UC30

| ID | Статус | Доказательство |
|---|---|---|
| UC01 | SYNTHETIC_PASS | Вопросы только из чисел и исключений на странице. Непрочитанная и повреждённая страница — пропуск, без выдуманного числа. `test_page_questions_come_from_the_page` |
| UC02 | SYNTHETIC_PASS | Настоящий PNG чужого окна не сохраняется. На паузе захват не снимает кадры. `test_foreign_png_is_dropped_and_pause_does_not_grab` |
| UC03 | SYNTHETIC_PASS | Фраза, кадр и длинная мысль не сливаются. Поправка меняет привязку, личная пометка остаётся. `test_this_keeps_the_note_and_the_correction` |
| UC04 | SYNTHETIC_PASS | Перебивание останавливает речь и оставляет слух. Задержка меньше 400 мс. Тишина не идёт в распознавание. `test_interrupt_stops_speech_not_listening`, `test_silence_and_echo_do_not_transcribe_into_chat` |
| UC05 | SYNTHETIC_PASS | См. строку зоны |
| UC06 | SYNTHETIC_PASS | `test_coursebook.py`: покрытие, продолжение, закрытая часть не complete |
| UC07 | SYNTHETIC_PASS | Повтор той же пары не плодит версию. Два разных текста хранят оба источника. `test_two_versions_keep_both_sources` |
| UC08 | SYNTHETIC_PASS | `test_practice_jail.py`, `test_isolation.py` |
| UC09 | SYNTHETIC_PASS локально; независимый оценщик BLOCKED | Сравнение baseline и навыка без модели. `test_practice_jail.py` |
| UC10 | SYNTHETIC_PASS | `test_agents.py` |
| UC11 | SYNTHETIC_PASS | Поддельное одобрение и отзыв не меняют файлы. `test_agents.py` |
| UC12 | SYNTHETIC_PASS | `test_phone_grant.py` |
| UC13 | SYNTHETIC_PASS | См. зону ядра: `recover_tasks`, повтор аренды. Эта ветка не трогала |
| UC14 | SYNTHETIC_PASS | `test_model_errors_stay_plain_and_hide_the_key` |
| UC15 | SYNTHETIC_PASS | MCP `uchenik_search` / `uchenik_read`: страница по cursor, raw с текстом, derived без текста, пустой профиль — отказ. `test_mcp_pages_raw_and_derived` |
| UC16 | SYNTHETIC_PASS | `test_uc16_cabinet_telegram_and_mcp_share_one_task`. Проба: `cabinet`, `telegram`, Claude Code, Codex, Kimi — один `task_id` |
| UC17 | SYNTHETIC_PASS логики; живое посещение BLOCKED | См. строку зоны |
| UC18 | OPEN | Чистая установка — зона сборки, не эта ветка |
| UC19 | SYNTHETIC_PASS логики; живой аккаунт BLOCKED | `test_coursebook.py`: две школы, стоп-урок, без скачивания |
| UC20 | SYNTHETIC_PASS | Открытый микрофон конференции оставляет только текст. Озвучка и эхо не становятся знанием. `test_conference_mic_forces_text`, `test_teacher_tts_and_echo_are_not_commands` |
| UC21 | SYNTHETIC_PASS части; живая пара BLOCKED | `test_telegram_bot.py`, `test_phone_grant.py`. Чужой user_id не пишет |
| UC22 | SYNTHETIC_PASS | См. зону подключения: `probes/check-mcp-clients.py` |
| UC23 | SYNTHETIC_PASS | См. зону ядра: `test_backup.py` |
| UC24 | SYNTHETIC_PASS | `test_transfer_checks_integrity_before_the_other_instance` |
| UC25 | SYNTHETIC_PASS | См. зону ядра: подпись через cryptography и откат миграции |
| UC26 | SYNTHETIC_PASS | `test_session_sample_stays_under_the_active_goal` |
| UC27 | SYNTHETIC_PASS | См. зону интерфейса: `test_passport_ui.py` |
| UC28 | SYNTHETIC_PASS | См. зону ядра: `test_core_security.py`. Песочница — `test_isolation.py` |
| UC29 | OPEN | Баланс провайдера не читался: платного API нет |
| UC30 | SYNTHETIC_PASS части подключения | `test_uc30_vscode_lesson_steps_without_a_hand_edit`. Живой урок в кабинете и Telegram не проводился |

### TG-A1–A8

| ID | Статус | Доказательство |
|---|---|---|
| TG-A1 | SYNTHETIC_PASS входа в коде; живой аккаунт BLOCKED | `test_shtirlits_login.py`: без программы Штирлица вход не идёт, симлинк не читается, сессия открытым текстом не пишется |
| TG-A2 | SYNTHETIC_PASS | Новый канал в папке сам не добавляется. `test_new_folder_channel_is_not_added_silently` |
| TG-A3 | SYNTHETIC_PASS логики; живая группа BLOCKED | См. строку зоны. Канал и группа с одним номером не смешиваются |
| TG-A4 | SYNTHETIC_PASS | Повтор, правка, FloodWait и остановка. `test_ingest_dedup_edit_and_model_gate`, `test_flood_stops_and_does_not_send` |
| TG-A5 | SYNTHETIC_PASS запрета отправки; согласие всех участников живьём BLOCKED | `send` в плане отвергается. Модель не получает текст канала без отдельного права |
| TG-A6 | BLOCKED | Фраза «изучи канал» не выдумывает чтение. Живого результата в VS Code нет. `test_study_phrase_does_not_invent_a_live_read` |
| TG-A7 | SYNTHETIC_PASS | Чтение идёт отдельным профилем. Файлы Штирлица эта ветка не меняла |
| TG-A8 | BLOCKED | Нет отдельной чистой Windows и macOS с разрешённым учебным маршрутом в этом прогоне |
