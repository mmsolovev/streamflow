# План развития тестирования

Дата замера: 09.11.2026
Команда замера:
`.venv\Scripts\python.exe -m pytest tests -q --cov=backend --cov=commands --cov=services --cov=telegram --cov=pipeline --cov=runtime --cov=database --cov=utils --cov=core --cov-report=term`

---

## 1. Текущее состояние

- **333 теста** в 24 файлах (`tests/`), все — юнит-тесты с фейками, без сети и без БД.
- **Общее покрытие: 26%** (4 060 из 15 632 операторов).
- Фронтенд: 5 файлов `*.test.ts` на 100 исходников (только `lib/` и `api/`),
  Vitest настроен; Playwright — 1 smoke-файл (`frontend/e2e/smoke.spec.ts`).

### Покрытие по пакетам

| Пакет | Операторов | Покрыто | % | Комментарий |
|---|---:|---:|---:|---|
| backend | 2 377 | 1 187 | **49,9%** | схемы почти 100%, роуты/репозитории — частично |
| telegram | 1 140 | 475 | **41,7%** | matcher/templates/entities — 94–100%, `service.py` (411 опер.) — 0% |
| runtime | 1 252 | 489 | **39,1%** | metrics 87%, repository/aggregation_jobs — ~31%, collector — 0% |
| database | 2 208 | 615 | **27,9%** | models.py 99,8%, остальное — разовые скрипты на 0% |
| services | 3 388 | 800 | **23,6%** | сильно размазано: есть 95% и есть 0% |
| pipeline | 3 518 | 429 | **12,2%** | в основном не покрыто |
| utils | 1 049 | 65 | **6,2%** | покрыт только time_utils/logger |
| core | 152 | 0 | **0%** | bootstrap бота |
| commands | 548 | 0 | **0%** | вся логика чат-команд |

### Что уже покрыто хорошо (не трогать)

- `backend/schemas/*` — 100%, `backend/routers/releases|health|meta` — 82–94%
- `telegram/entities|templates|matcher|post_edit` — 94–100%
- `services/stats_history` 95%, `runtime/metrics` 87%, `utils/time_utils` 100%
- `database/models` 99,8% (побочно, при импорте)

### Критические дыры (0%, крупные)

| Файл | Опер. | Суть |
|---|---:|---|
| telegram/service.py | 411 | оживление анонсов, aiogram-хендлеры |
| runtime/collector.py | 282 | EventSub-сбор метрик |
| services/lost_movie_service.py | 261 | логика `!фильм`/`!сериал` (чистый JSON-стейт) |
| services/eventsub_service.py | 255 | подписки EventSub (сеть) |
| utils/telegram_emoji_check.py | 240 | парсинг эмодзи из постов |
| utils/telegram_channel_info.py | 165 | парсинг записи о канале |
| utils/db_manage.py | 164 | CLI-утилиты БД |
| utils/telegram_vod_link.py | 127 | извлечение VOD-ссылок |
| services/timer_service.py | 112 | `!таймер` (чистые функции + asyncio) |
| services/streams_service.py | 96 | `!стримы` |
| core/bot.py | 96 | инициализация бота |
| commands/* (14 модулей) | 548 | все чат-команды |

### Крупное, но плохо покрытое (1–49%)

- `services/hltb_service.py` — 19,8% из 334
- `services/recommendations_service.py` — 24,7% из 259
- `backend/routers/auth.py` — 26,8% из 209 (**security**)
- `backend/routers/telegram_post_edit.py` — 18,2% из 198
- `backend/repositories/streams.py` — 14,3% из 182, `games.py` — 18,2% из 143
- `services/user_service.py` — 44,2%, `services/chat_log_service.py` — 42,5%
- `runtime/repository.py` — 31,4% из 309

---

## 2. Критерии приоритизации

1. **Влияние на пользователя**: чат-команды (бот) и веб-интерфейс > ETL > разовые скрипты.
2. **Стоимость теста**: чистые функции и модули с фейками — дёшево и сразу;
   модули, завязанные на сеть/БД, — дорого (сначала выделить чистое ядро).
3. **Риск регрессии**: security (OAuth, CSRF, шифрование токенов), права,
   деньги данных (ETL-нормализация) — выше косметики.
4. **Не тестировать**: разовые миграционные/сервисные скрипты
   (`database/migrate_to_pg.py`, `sync_*.py`, `seed_*.py`, `backfill_*.py`,
   `remap_*.py`, `merge_duplicate_games.py`), CLI-обёртки
   `pipeline/orchestrator/*` (тонкий glue поверх уже покрытых функций),
   `bot.py` (сборка, проверяется интеграционно).

Покрытие — индикатор, а не цель: критерий этапа — наличие тестов на
описанные функции, а не достигнутый процент.

---

## 3. Пошаговый план

### Этап 0. Инфраструктура (0,5 дня)

- [x] `pytest`, `pytest-asyncio` в `requirements.txt` и `.venv`
- [x] `pytest.ini` (testpaths, pythonpath, asyncio_mode=auto)
- [x] `pytest-cov` установлен, замер выполняется командой из шапки
- [x] Добавить в `README.md` и `AGENTS.md` команду замера покрытия
- [x] Добавлен `.coveragerc` с `source` и исключениями tests/storage/alembic/
      frontend, venv, разовых CLI и миграционных скриптов
- [ ] Договориться о пороге `fail_under` (пока не ставить — план его не требует)

### Прогресс после первого батча (10.11.2026)

- **830 тестов**, общий coverage — **44,1%** (6 986 из 12 508 операторов;
  срез 10.11.2026).
- Критичные security-модули на этом срезе: `backend/deps.py` — 92,2%,
  `backend/routers/auth.py` — 93,3%, `backend/routers/admin.py` — 76,9%,
  `backend/security/sessions.py` — 100%,
  `token_crypto.py` — 100%, `twitch_oauth.py` — 98,1%,
  `twitch_tokens.py` — 100%.
- Добавлены тесты границ прав и жизненного цикла service-ban в
  `tests/test_admin_security.py`; основной orchestration `recommend_game`
  проверяется в `tests/test_recommendations_flow.py` (49,8% по модулю).
- CSRF проверен не только напрямую на dependency, но и на реальном FastAPI
  write-маршруте с подменённой тестовой сессией.
- Предыдущий первый батч поднял показатель до 43,7%; дополнительный
  security-набор поднял текущий срез до 44,1%.

### Этап 1. Чистая логика services и utils — ПРИОРИТЕТ 1 (2–3 дня)

Даёт ≈ +7 п.п. (26% → ~33%). Всё тестируется без сети и БД.

- [x] `services/timer_service.py` (112): `parse_time` (форматы `10м`, `1ч`,
      мусор), `format_time_left`, `build_status_message`, `_prune`;
      `start/stop_timer` и `start/stop_return_timer` — с фейковым `ctx.send`
      и подменённым `time.time()`
- [x] `services/lost_movie_service.py` (261): `_normalize_hhmm`,
      `_find_episode`, `_next_ref`, `increment_episode`,
      `format_current_episode_for_chat`, `format_movie_for_chat`,
      `set_started_time` — весь стейт через `tmp_path` (функции читают JSON
      из пути; если путь захардкожен — подменять через monkeypatch)
- [x] `services/streams_service.py` (96) — сборка ответа `!стримы` на данных
- [x] `services/holiday_service.py` (70) — выборка и форматирование праздников
- [x] `services/info_service.py` (56) — форматирование `!инфо`
- [x] `services/reply_layout_service.py` (79) — раскладка ответов
- [x] `services/games_service.py` — поиск/форматирование и async-ветки lookup
- [x] `utils/censor.py` (74), `utils/time_format.py` (19), `utils/cooldowns.py`
      (21), `utils/delays.py` (12), `utils/cache.py` (19), `utils/inflight.py` (31)
- [x] `services/hltb_service.py` — тесты чистого ядра: `_sanitize`,
      `_strip_subtitle`, `_zero_to_none`, `_build_hltb_patch`,
      `_build_message`, `_format_times`, `parse_hltb_id`, `clean_user_query`,
      `_pick_best_match` (с фейковыми entry)
- [x] Довести `services/hltb_service.py` до цели ≥ 50% покрытия
- [x] `services/recommendations_service.py` — чистые и приоритетные flow-тесты:
      `recommend_game` проверяет дубликаты, already-streamed, лимит, IGDB,
      commit и streamer-interest; чистые:
      `_format_add_message`, `_format_limit_suffix`, `_parse_igdb_score`,
      `_make_result`/`_make_fake_*`, `_is_streamer_recommendation`
- [x] `services/user_service.py` — bulk-ветки
- [x] `services/stats_aggregation_service.py` — остальные ветки

**Критерий готовности**: каждый перечисленный модуль ≥ 70% или покрыты все
чистые функции; прогон `pytest -q` зелёный; `--cov` по services ≥ 45%.

### Этап 2. Security и auth backend — ПРИОРИТЕТ 1 (2 дня)

Риск выше всего: токены, куки, CSRF. Даёт ≈ +3,5 п.п. (~37%).

- [x] `backend/security/token_crypto.py`: roundtrip encrypt/decrypt,
      `decrypt_stored_token(None)`, ошибка при битом Fernet-токене
- [x] `backend/security/sessions.py`: `hash_secret`, атрибуты куки
      (`attach/clear_session_cookie`, `attach/clear_csrf_cookie`,
      `attach/clear_oauth_state_cookie`) — фейковый `Response`
- [x] `backend/security/twitch_oauth.py`: `build_authorize_url`
      (scope, state, urlencode); `exchange_code`/`fetch_twitch_user`/
      `refresh_access_token` — с моком HTTP (respx или `unittest.mock`)
- [x] `backend/security/twitch_tokens.py`: `_access_token`/`_refresh_token`
      из заголовка, `_rotate` — fake-сессия
- [x] `backend/routers/auth.py`: полный флоу login → callback
      (state-кука, неверный state, 503 без конфига, exchange с моком),
      logout, поведение `get_current_user` с битой кукой
- [x] `backend/routers/admin.py` — owner protection, запрет эскалации,
      отзыв сессий и аудит при смене роли; service-ban create/lift,
      дубликаты и попытки снять чужое ограничение
- [x] `backend/routers/telegram_post_edit.py` — валидация шаблонов,
      404/403-ветки

**Критерий**: auth-роут ≥ 70%, security-пакет ≥ 80%; отдельные тесты на
каждый код ошибки (401/403/404/409/503).

### Этап 3. Чат-команды `commands/` — ПРИОРИТЕТ 2 (3 дня)

0% → цель ~70% по пакету (+2,5 п.п. → ~40%).

Подход: команды регистрируются внутри `setup(bot)` через декоратор
`twitchio.ext.commands.command`. Порядок теста:

1. Фейковый `bot` с методом `add_command`, собирающий команды в словарь;
   патчим `services.command_registry.register_command`, чтобы не писать в БД.
2. Вызываем `setup(fake_bot)`.
3. Вызываем `command.callback(fake_ctx, args=...)` с `SimpleNamespace`-контекстом
   (`author`, `send`, `channel`), патча `utils.cooldowns`,
   `utils.delays.human_delay`, `services.authz_service.resolve_actor`.

- [x] Общий хелпер-фикстура `tests/conftest.py`: `make_ctx()`,
       `load_commands()` — чтобы каждый файл не дублировал обвязку
- [x] `commands/timer.py` — статус/стоп/возврат, проверка `has_access`
       (модератор, роль, отказ)
- [x] `commands/games.py`, `commands/streams.py`, `commands/hltb.py` —
       парсинг аргументов и формат ответа (патчим сервисы)
- [x] `commands/recommendations.py` — ветки `+`/`-`/`--`, права
- [x] `commands/holiday.py`, `commands/help.py`, `commands/info.py`,
       `commands/r.py`, `commands/movies.py`, `commands/time_runtime.py`
- [x] `commands/admin.py`, `commands/gpt.py` — только ветки прав
       (`ADMIN_COMMANDS`), сами вызовы LLM/админки мокать
- [x] Регрессионный тест: каждый модуль после `setup()` регистрирует
       команду с непустым описанием (сверка с `docs/CHAT_COMMANDS.md`)

**Критерий**: ≥ 30 тестов на commands, пакет ≥ 60%.

### Этап 4. Роуты и репозитории backend — ПРИОРИТЕТ 2 (2–3 дня)

+4–5 п.п. → ~45%.

- [x] `backend/repositories/filters.py` и `list_query.py` — сборка
       WHERE/сортировки/пагинации, проверкой скомпилированного SQL
       (паттерн `executed_sql()` уже есть в `test_backend_api.py`)
- [x] `backend/repositories/games.py`, `streams.py`,
       `releases.py`, `recommendations.py`, `hltb.py` — fake-сессия +
       проверка SQL и маппинга строк
- [x] `backend/routers/games.py`, `streams.py`, `users.py`,
       `recommendations.py`, `bot_commands.py` — дотестировать ветки,
       не попавшие в `test_backend_api.py` (права, 404, агрегаты)
- [x] `backend/deps.py` — `get_streamer_id`, `get_current_user` с фейками
- [x] `backend/security/maintenance.py` — `cleanup_expired_sessions`

**Критерий**: backend ≥ 60%.

### Этап 5. ETL: transform, delivery, ingest — ПРИОРИТЕТ 3 (3 дня)

+7 п.п. → ~52%. Это «деньги данных»: ошибки здесь дорого стоят.

- [x] `pipeline/transform/utils_transform.py`: `normalize_key`,
      `parse_csv`, `dedup_keep_order`, `normalize_genres_text`
- [x] `pipeline/transform/streams_transform.py`: `is_match`,
      `pick_vod_candidates`, `build_vods_index`,
      `extract_stream_id_from_vod` — таблица кейсов VOD↔стрим
- [x] `pipeline/transform/igdb_transform.py`: `parse_release_date`,
      `pick_best_match`, `build_rating_text`, `extract_steam_url`
- [x] `pipeline/transform/stream_page_transform.py`,
      `recommendations_transform.py`, `twitchtracker_transform.py`,
      `games_transform.py`
- [x] `pipeline/delivery/sheets_utils.py`, `sheets_games`,
      `sheets_releases` — row-builders, comparable-row и форматирование
      `test_sheets_flags_source_of_truth.py` (row-builders, comparable-row)
- [x] `pipeline/delivery/sheets_streams.py`, `sheets_recommendations.py`,
      `sheets_header.py` — row-билдеры и форматирование с фейками
- [x] `pipeline/ingest/twitchtracker_parser.py` — HTML-файлы в
      `tests/fixtures/`, граничные случаи (склеенные страницы, битый HTML,
      пустые секции)
- [x] `pipeline/ingest/igdb_api.py` и `hltb_client.py` — мок HTTP/клиента,
      нормализация ответов, фоллбэки
- [x] `pipeline/load/*` — только чистые функции маппинга (остальное
      покрывается интеграционно на Этапе 8)

**Критерий**: transform ≥ 70%, delivery ≥ 50%, ingest ≥ 50%.

### Этап 6. Telegram: остатки и utils — ПРИОРИТЕТ 3 (2–3 дня)

+4–5 п.п. → ~57%.

- [x] `utils/telegram_vod_link.py`: разбор кандидатов и dry-run правки
- [x] `utils/telegram_channel_info.py`: нормализация chat ref, права и API-ошибки
- [x] `telegram/announcements.py` — сериализация, CRUD-запросы и снапшоты
- [x] `telegram/vod_jobs.py`, `post_edit_store.py` — очередь, статусы и backoff
- [x] `telegram/handlers.py` — channel-post / edited-post с fake-сессией
- [x] `telegram/service.py` — отбор поста, очередь и правка с моками
      aiogram/Twitch API-вызовов
- [x] `utils/telegram_emoji_check.py` — файла нет в текущем репозитории;
      устаревший пункт плана снят

**Критерий**: telegram ≥ 70%.

### Этап 7. Runtime: остатки — ПРИОРИТЕТ 3 (2 дня)

+2 п.п. → ~59%.

- [x] `runtime/repository.py`: fake-сессия, SQL-проверки — финализация,
       сэмплы, `enqueue_stats_job` (частично есть)
- [x] `runtime/aggregation_jobs.py`, `session.py`, `utils.py`, `storage.py`,
      `sampler.py`
- [x] `runtime/collector.py`: тесты уровня решений
      (маппинг событий EventSub → сэмплы) с моком TwitchIO-подписок;
      сетевой цикл не покрывать

### Этап 8. Асинхронные ветки сервисов + authz — ПРИОРИТЕТ 3 (2 дня)

+3 п.п. → ~62%.

- [x] `services/authz_service.py` (63% — дотестить): `resolve_actor`
      (fake-БД), `Actor.can` с service-ban, `apply_owner_bootstrap`
      все ветки
- [x] `services/recommendations_service.py` — `recommend_game` целиком на
      fake-сессии: лимиты, дубликаты, `already_streamed`, права
      (сейчас 25%)
- [x] `services/hltb_service.py` — `get_hltb_info`/`_resolve_game` на
      fake-сессии с моком `_search_hltb`
- [x] `services/chat_log_service.py` (43% — дотестить), `user_service` (44%),
      `recording_service` (40%), `streamer_service` (27%), `token_service` (17%),
      `twitch_ban_service` (23%)
- [x] `services/command_usage_service.py`, `deferred_service.py`,
      `command_registry.py`

**Критерий**: перечисленные сервисы ≥ 60% — факт 96.2% (1756 stmt,
67 miss); весь набор тестов: 1305 passed.

### Этап 9. Интеграционные тесты с PostgreSQL — ПРИОРИТЕТ 4 (3–5 дней)

Отдельный маркер, по умолчанию не запускаются (нужен `docker compose up -d db`):

- [ ] Добавить маркер `integration` в `pytest.ini` (`markers =`),
      фикстуру тестовой БД (отдельная схема/БД, `alembic upgrade head`,
      truncate между тестами), пропуск без `TEST_DATABASE_URL`
- [ ] Тесты репозиториев в реальном SQL: фильтры, агрегаты, пагинация,
      VOD-маппинги (`backend/repositories/*`)
- [ ] `pipeline/load/*` — upsert/дедупликация игр, участников, стримов
- [ ] Миграции: `alembic upgrade head` на чистой БД + `downgrade -1`
      для последней ревизии
- [ ] Команда запуска в README:
      `$env:TEST_DATABASE_URL="..."; .venv\Scripts\python.exe -m pytest -m integration`

### Этап 10. Фронтенд — ПРИОРИТЕТ 4 (по мере сил)

- [ ] Vitest: тесты для `features/*` и `hooks/*` (сейчас 5/100 файлов) —
      логика фильтров, пагинации, маппинг ответов API
- [ ] `api/client.test.ts` — расширить: CSRF, обработка 401, ретраи
- [ ] Playwright: расширить smoke на авторизацию и админку (сейчас только
      чтение разделов); по возможности — фейковый backend (MSW или route-mock),
      чтобы e2e не зависел от реального сервера

---

## 4. Целевые метрики

| Веха | После этапов | Покрытие | Тестов (≈) |
|---|---|---:|---:|
| Сейчас | — | 26% | 333 |
| Быстрые победы | 1–2 | ~37% | ~550 |
| Ядро покрыто | 3–5 | ~52% | ~800 |
| Полный юнит-слой | 6–8 | ~62% | ~1 000 |
| + интеграция с БД | 9 | ~70% | ~1 100 |

Фронтенд — отдельная метрика: покрытие Vitest по `src/` (сейчас единицы),
цель — логика `features/` и `hooks/`.

## 5. Общие правила

1. Юнит-тесты не ходят в сеть и не трогают реальную БД: только фейки
   (паттерн `FakeSession` из `tests/test_backend_api.py`), моки HTTP и
   `tmp_path` для файлов.
2. Новый код в перечисленных модулях — только вместе с тестом.
3. Замер покрытия — командой из шапки; результат сравнивать с вехами выше.
4. Порядок этапов можно менять местами внутри приоритета, но этапы 1–2
   (чистая логика + security) — первыми: максимальный эффект при
   минимальной стоимости.
5. Прогон перед коммитом: `.venv\Scripts\python.exe -m pytest tests -q`
   (по AGENTS.md), фронтенд: `npm run lint && npm run typecheck && npm test`.
