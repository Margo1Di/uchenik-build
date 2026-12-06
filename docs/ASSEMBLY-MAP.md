# Карта сборки

Ученик собирается из готового. Свой код — клей и русские подписи. Архивы Штирлица не менять.

| Функция | Сейчас | Откуда брать | Решение |
|---|---|---|---|
| Telegram, одна кнопка | Самописный бот BotFather | Штирлиц `desktop_login.py`, `desktop_setup.py`, `personal.py`, `telegram_reader.py`, `telegram_folders.py`. Копия в `vendor/shtirlits`. opentele2 1.2.1 MIT, Telethon 1.44.0 MIT | Вызвать его скрипты. Бот не писать |
| Поиск по знаниям | Свой FTS | QMD, [tobi/qmd](https://github.com/tobi/qmd) MIT, 31868★, push 2026-12-05. Память — Тея | Заменить FTS на QMD, когда дойдём |
| MCP | Уже SDK | [python-sdk](https://github.com/modelcontextprotocol/python-sdk) MIT, 25070★, push 2026-12-01 | Оставить |
| Копии | Свой backup | Фотоархив `package_release.py` / копии с SHA | Их правило, не новый архиватор |
| Выпуск ученику | Tauri + приглашение в закрытый репозиторий | Фотоархив и `install_student.py` Штирлица | Окно Tauri оставить. Выпуск — их схема |
| Окно | Tauri | [tauri](https://github.com/tauri-apps/tauri) Apache-2.0, 113587★, push 2026-12-05 | Оставить |
| Кадр экрана | Свой `capture.py` | [python-mss](https://github.com/BoboTiG/python-mss) MIT, 1294★, push 2026-12-05 | Пока работает свой кадр. Замена на mss — следующим шагом |
| Голос | sherpa-onnx | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) Apache-2.0, 16464★, push 2026-12-05 | Оставить |
| Нейросеть ученика | openai-python | [openai-python](https://github.com/openai/openai-python) Apache-2.0, 32315★, push 2026-12-05 | Оставить. Адрес пустой |
| Школа в браузере | Уже стоящий Chrome/Edge | Playwright качает свой браузер, в простой не класть | Оставить системный браузер |
| Расписание | Свой список | Файлы расписания Штирлица | Их файлы, не новый календарь |
| Повторение | Нет | [py-fsrs](https://github.com/open-spaced-repetition/py-fsrs) MIT, 544★, push 2026-11-29 | Встроить, формулу не писать |
| Навыки | Свой список | [agentskills](https://github.com/agentskills/agentskills) Apache-2.0, 27900★ | Формат их, Hermes не ставить |
| Секреты | DPAPI и keyring | `personal.py` и `macos_vault.py` Штирлица | Для Telegram — его хранилище |
| Учимся вместе | Нет | Пакет Markdown, владелица дополняет без программиста | Просмотр и прогресс — клей |
| Вебинар | Кадр, голос, энциклопедия уже есть | Тот же захват и sherpa | Одна кнопка поверх окна |
| Аудит 09, A01–A26 | Ворота открыты | Библиотеки, которая их закрывает, нет | LIVE_PASS не ставить |

Зависимость opentele2 1.2.1: tgcrypto-pyrofork, LGPL-3.0. В репозиторий не копируется.
