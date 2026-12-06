# Контракт ядра для экранов обучения и развития

Экраны рисует ветка `fix/ui-passport`. Здесь только HTTP ядра. Тексты ответов уже по-русски. Кнопка ничего не записывает, пока человек не подтвердил редакцию в окне.

Все изменения требуют заголовок `Idempotency-Key` (UUID). Повтор с тем же ключом и тем же телом возвращает тот же ответ.

## После обучения

`GET /v1/learning/outcome`

- `studied` — что изучено (название, урок, статус).
- `give` — кому из найденных агентов что добавить. Кнопки: Добавить и Отмести.
- `missing` — каких навыков или агентов нет. Кнопки: Создать и Отмести.
- `registry` — прочитанные агенты и навыки (Claude Code `.claude/agents` и `.claude/skills`, Codex, Kimi).
- `instructions` — глобальные инструкции только для чтения. Их нельзя менять.
- `written` в этом ответе всегда ложь: список ничего не записывает.

`POST /v1/learning/add` тело `{change_id, expected_version}` — показать diff, не писать файл.

`POST /v1/learning/create` тело `{change_id, expected_version}` — карточка нового агента или навыка, не писать файл.

`POST /v1/learning/dismiss` тело `{change_id, expected_version}` — отмести. Файлы не меняются.

У пункта есть `diff`, `digest` (sha256), `base_sha`, `after_sha`, `version`, `target` (относительный путь, не абсолютный).

## Одобрение

`POST /v1/human-approval/challenge` тело `{proposal_id, version, digest}`.

`proposal_id` — id пункта из outcome. Ответ содержит `challenge_id`, `nonce`, `version`, `digest`. Это ещё не запись.

Подтверждение записи в настоящего агента приходит из привязанного Telegram: бот присылает кнопку «Разрешить», в тексте кнопки видны sha256 и код. Нажатие принимает только `user_id`, к которому бот привязан. Тот же запрос по HTTP, из MCP или из оболочки без этой кнопки ничего не записывает.

На Windows окно CredUI и на macOS LocalAuthentication — второй такой путь, если экран есть. Сокет `approval.json` по-прежнему не даёт права писать в программы ученика: он годится только для тестовой копии.

Адрес сокета лежит в файле `approval.json` рядом с базой `uchenik.sqlite`. По HTTP этот адрес не отдаётся. Окно отправляет в сокет одну строку JSON:

`{"challenge_id","nonce","digest","version"}`

Ответ сокета: `{"ok": true}` или `{"ok": false, "detail": "..."}`.

`POST /v1/human-approval/confirm` тело `{challenge_id, nonce, version, digest, scope_id, budget_id}`.

`scope_id` для этой зоны — `test-agent`, `budget_id` — `0`. Без сообщения в сокет ответ 403, даже если заголовок говорит, что это человек. Повтор того же кода — отказ. Если файл программы уже изменился — отказ, байты не трогаются.

`POST /v1/changes/{id}/apply` тело `{expected_version, approval_id}`.

Сначала пишет тестовую копию `test-agents/work/...` и проверяет способность. Если подтверждение пришло кнопкой Telegram или системой, затем пишет файл агента или навыка (`.claude/agents`, `.claude/skills`, Codex, Kimi). Глобальные `CLAUDE.md` и `AGENTS.md` не меняются. `production_written` говорит, записан ли настоящий файл. Если проверка не прошла, обе записи откатываются. Откат возвращает байты настоящего файла как были.

`POST /v1/change-executions/{id}/rollback` тело `{expected_version, approval_ref}`.

Возвращает тестовую копию. `approval_ref` — тот же `challenge_id`.

## Курс

`POST /v1/sources` тело `{type, origin, title}`. `type`: `browser`, `file` или `meeting`. Содержимое школы не читается. `origin` — ссылка `https://...`.

`POST /v1/rights` тело `{source_scope: {origin}, effects, purpose, evidence_refs?, expires_at?}`.

`effects`: `metadata`, `read`, `capture`, `retain`, `infer`, `external_model`, `derived`, `share`. Без `read` ядро не открывает уроки и не скачивает видео.

`POST /v1/learning-plans` тело `{source_id, lesson_ids, scope_id, context_id?}`. Невыбранные уроки не открываются.

`GET /v1/courses` — список школ.

`GET /v1/lessons/{id}/coverage` — состояние урока: `covered`, `partial`, `locked`, `not_collected`, `unknown`. Закрытый урок не становится пройденным.

`GET /v1/kurs` дополнительно отдаёт `schools`, `coverage` и `written: false`. Старое поле `offers` больше не собирается из карточек программ. Кнопка «Внедрять» (`adopt`) ничего не записывает и просит открыть «Развитие».

Видео плеера ядро не скачивает. Позиция плеера — отдельная часть урока. Пока она не покрыта, курс не считается завершённым.
