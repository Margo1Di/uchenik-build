# Состояние зоны «обучение, практика, развитие агентов»

Ветка `fix/learning`. База `public-export`. Комплект: `origin/main` docs/kit v1.1 и `docs/UCHENIK-FINAL-AUDIT-09-v1.1.md`.

Статусы комплекта: OPEN / IMPLEMENTED / SYNTHETIC_PASS / LIVE_PASS / BLOCKED / FAIL.
Живой приёмки (LIVE_PASS) нет: нет независимого проверяющего, нет её ноутбука и нет обычного аккаунта школы. Зелёный тест на этой машине — это SYNTHETIC_PASS.

## Практика

| ID | Статус | Доказательство |
|---|---|---|
| R07 | SYNTHETIC_PASS | `core/tests/test_practice_jail.py`, `test_knowledge.py` test_practice_* |
| BUILD-07 | SYNTHETIC_PASS | исполнитель в chroot без сети, рубрика из текста метода |
| UC08 | SYNTHETIC_PASS | артефакт `result.json`, ошибка карточки и повтор после исправления, выход за область не проходит |
| UC09 | SYNTHETIC_PASS | три новые задачи N1–N3, сравнение без навыка и с навыком локальным исполнителем; модель не вызывалась. Независимый оценщик — BLOCKED |
| A09 | SYNTHETIC_PASS | скрытая вариация «дата / подпись» в тесте. Карточка с id A и пустым полем не засчитывается. Запечатанная вариация проверяющего в репозитории отсутствует — LIVE BLOCKED |
| P-05 | SYNTHETIC_PASS на Linux | chroot без сети, чужой файл не виден. macOS `sandbox-exec` и Windows AppContainer написаны и стоят в `.github/workflows/isolation.yml`. Прогон 47657620190 на ubuntu/windows/macos не стартовал: GitHub отказал из-за лимита оплаты, шаги тестов не выполнялись |
| F5 | SYNTHETIC_PASS | публичная таблица больше не является зашитым ответом. Ответы проверяющего (REVIEWER-KIT) сюда не клались |
| S03 | SYNTHETIC_PASS | `POST /v1/practice` по-прежнему ждёт подтверждения человека и не стартует от роли machine |

## Агенты и одобрение

| ID | Статус | Доказательство |
|---|---|---|
| R11 | SYNTHETIC_PASS | `core/tests/test_agents.py`: читаются `.claude/agents`, навыки, опись инструкций |
| R12 | SYNTHETIC_PASS | кнопка привязанного Telegram или системное окно. Сокет сам по себе пишет только тестовую копию. Глобальные `CLAUDE.md` и `AGENTS.md` не меняются |
| BUILD-08 | SYNTHETIC_PASS | точный diff и sha256 в `GET /v1/learning/outcome` |
| BUILD-09 | SYNTHETIC_PASS для тестового агента | резерв, проверка «умеет», откат если проверки нет |
| UC10 | SYNTHETIC_PASS | реестр → пункт с diff, хешем, целью и откатом |
| UC11 | SYNTHETIC_PASS | без сокета, повтор, чужая база и глобальный файл не меняют ни одного байта |
| UC12 | SYNTHETIC_PASS | после кнопки Telegram: тестовый агент, затем настоящий файл, откат байт в байт. `core/tests/test_phone_grant.py` |
| P06, P07 | SYNTHETIC_PASS | `POST /v1/human-approval/challenge` и `confirm`; confirm без сокета — 403 |
| A10 | SYNTHETIC_PASS на Linux | см. P-05 |
| A11 | SYNTHETIC_PASS для канала окна; независимая личность ОС — BLOCKED | сокет того же пользователя не считается правом писать в Claude/Codex/Kimi |
| A19 | SYNTHETIC_PASS | новый агент создаётся как пункт «не хватает», файл появляется только после цепочки и только в тестовой копии |

## Курс

| ID | Статус | Доказательство |
|---|---|---|
| R16 | SYNTHETIC_PASS | без права `read` уроки не открываются. `yt-dlp` и `subprocess` из `kurs.py` убраны |
| UC06 | SYNTHETIC_PASS | `core/tests/test_coursebook.py`: 15 уроков, продолжение с места, итог не complete, пока есть закрытый или не покрытый плеер |
| UC19 | SYNTHETIC_PASS логики; живой аккаунт BLOCKED | две школы, закрытый урок не обходится, плеер без скачивания. Входа в настоящую школу здесь нет |
| A07 | SYNTHETIC_PASS | опись known/unknown и состояние урока |
| A08 | SYNTHETIC_PASS для школы | `POST /v1/rights` до чтения. Права Telegram в этой зоне не менялись |
| A21 | SYNTHETIC_PASS | несколько школ и стоп-урок. Живой плеер школы — BLOCKED |
| L02, L06, L18, L20 | SYNTHETIC_PASS | `POST /v1/sources`, `POST /v1/learning-plans`, `GET /v1/lessons/{id}/coverage`, `POST /v1/rights` |

Кнопка «Внедрять» (`adopt`) больше не пишет файл в папку Ученика.

Контракт для ветки экранов: `docs/LEARNING-API.md`.
