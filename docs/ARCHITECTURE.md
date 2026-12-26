# Архитектура проекта

## 1. Общая структура (System Context)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        ВНЕШНИЕ СИСТЕМЫ                                      │
│                                                                             │
│  ┌──────────┐  ┌──────────┐  ┌───────┐  ┌───────────────┐  ┌──────────┐   │
│  │ Twitch   │  │ IGDB API │  │ HLTB  │  │ Google Sheets  │  │ g4f/GPT  │   │
│  │ IRC/API  │  │ (игры)   │  │(время │  │ (UI/хранение)  │  │(описания)│   │
│  │ /EventSub│  │          │  │прох.) │  │                │  │          │   │
│  └────┬─────┘  └────┬─────┘  └───┬───┘  └───────┬───────┘  └─────┬────┘   │
│       │             │            │               │                │        │
└───────┼─────────────┼────────────┼───────────────┼────────────────┼────────┘
        │             │            │               │                │
   ┌────▼─────────────▼────────────▼───────────────▼────────────────▼────┐
   │                            ПРОЕКТ                                     │
   │                                                                       │
   │  ┌──────────────────────────────────────────────────────────┐        │
   │  │                    PIPELINE (ETL)                        │        │
   │  │  ┌──────────┐  ┌──────────┐  ┌────────┐  ┌──────────┐  │        │
   │  │  │  INGEST   │  │ TRANSFORM│  │  LOAD   │  │ DELIVERY │  │        │
   │  │  │ (сбор)    │─►│ (чистка, │─►│ (запись │─►│ (выгрузка)│  │        │
   │  │  │           │  │ обогащ.) │  │ в PG)   │  │          │  │        │
   │  │  └──────────┘  └──────────┘  └────────┘  └──────────┘  │        │
   │  │       ▲                            │                      │        │
   │  │       │   ┌────────────────────────┘                      │        │
   │  │       │   │  PostgreSQL                                    │        │
   │  │       └───┴───────────────────────────────────────────────┘        │
   │  └──────────────────────────────────────────────────────────┘        │
   │                                                                       │
   │  ┌──────────────────────────────────────────────────────┐            │
   │  │              CONSUMERS (Бот и сервисы)                │            │
   │  │                                                       │            │
   │  │  ┌────────────┐  ┌──────────────┐  ┌───────────────┐ │            │
   │  │  │  Twitch IRC │  │   EventSub   │  │  Runtime       │ │            │
   │  │  │  (bot.py,   │  │  (eventsub_  │  │  Stream        │ │            │
   │  │  │   core/)    │  │   service)   │  │  Collector     │ │            │
   │  │  │  ◄─чат      │  │  ◄─Live-ивенты│  │  (live-       │ │            │
   │  │  │  команды    │  │  (raid,start,│  │   метрики)     │ │            │
   │  │  │             │  │  channel_upd)│  │               │ │            │
   │  │  └────────────┘  └──────────────┘  └───────────────┘ │            │
   │  └──────────────────────────────────────────────────────┘            │
   │                                                                       │
   │  ┌──────────────────────────────────────────────────┐                │
   │  │              ORCHESTRATOR (CLI)                   │                │
   │  │  import_json_to_db  │  sync_sheets  │  import_   │                │
   │  │  parse_streams_json │               │  igdb_     │                │
   │  │  parse_games_json   │               │  releases  │                │
   │  │                     │               │            │                │
   │  │  enrich_descriptions_with_gpt                     │                │
   │  └──────────────────────────────────────────────────┘                │
    └───────────────────────────────────────────────────────────────────────┘
```

Потребители данных: чат-бот, `runtime`-сборщик, `FastAPI` API + React SPA,
Telegram-сервис. Все используют общий слой `services/` и `PostgreSQL`;
`pipeline/` отвечает за ETL и синхронизацию с Google Sheets.

---

## 2. Слой Pipeline (ETL)

```
pipeline/
│
├── ingest/                          # Сбор — читает внешние источники
│   ├── twitch_api.py                #   Twitch Helix API: VOD list, channel info
│   ├── igdb_api.py                  #   IGDB API: game metadata, upcoming releases
│   │                                #     + sliding-window rate limiter (4 req/s)
│   │                                #     + in-memory TTL cache (1h)
│   ├── hltb_client.py               #   HowLongToBeat: время прохождения игры
│   └── twitchtracker_parser.py      #   TwitchTracker HTML→dataclass (стримы, игры)
│
├── transform/                       # Трансформация — чистые функции, без I/O
│   ├── utils_transform.py           #   Нормализация строк, жанров, дедупликация
│   ├── streams_transform.py         #   Вычисление жанров стрима по заголовку
│   │                                #   VOD matching (по дате ±1д, пересечению названий)
│   ├── games_transform.py           #   Решение, какие поля GameMeta нужно обогатить
│   ├── igdb_transform.py            #   Парсинг IGDB payload: даты, платформы, жанры
│   ├── twitchtracker_transform.py   #   Склейка дубликатов игр из нескольких HTML-страниц
│   ├── sheets_transform.py          #   Нормализация строк для Google Sheets (padding)
│   └── recommendations_transform.py #   Статусы рекомендаций (upcoming/released/streamed)
│
├── load/                            # Загрузка — пишет в PostgreSQL (через SQLAlchemy async)
│   ├── load_streams.py              #   Stream upsert, VOD sync, started_at/ended_at
│   ├── load_participants.py         #   User get_or_create, streamers_on_stream M2M
│   ├── load_stream_games.py         #   StreamGame association (порядок игр в стриме)
│   ├── load_games.py                #   Game get_or_create + GameAlias
│   ├── load_game_meta.py            #   GameMetadataIGDB / GameMetadataHLTB: обогащение
│   ├── load_game_stats.py           #   TT-поля GameStats: avg_viewers, followers_per_hour
│   └── load_recommendations.py      #   game_recommendations CRUD + streamer_games
│
├── delivery/                        # Доставка — выгружает данные вовне
│   ├── sheets_utils.py              #   Shared: upload_table, get_or_create_worksheet
│   ├── sheets_header.py             #   Шапка "Tabula Streams" (мерж ячеек, тема)
│   ├── sheets_games.py              #   Лист ИГРЫ (sync + safe-sync)
│   ├── sheets_streams.py            #   Лист СТРИМЫ
│   ├── sheets_releases.py           #   Лист РЕЛИЗЫ (с обратным отсчётом)
│   ├── sheets_recommendations.py    #   Лист СОВЕТЫ
│   ├── sheets_movies.py             #   Лист ФИЛЬМЫ
│   ├── sheets_commands.py           #   Лист КОМАНДЫ
│   ├── sheets_catalog.py            #   Оформление резервных каталогов
│   ├── sheets_bot_info.py           #   Лист БОТ (legacy)
│   └── json_twitchtracker.py        #   JSON legacy-формат (storage/streams.json, games.json)
│
└── orchestrator/                    # Оркестрация — CLI-сборки слоёв в рабочие скрипты
    ├── parse_streams_json.py        #   HTML → JSON (Ingest → Delivery)
    ├── parse_games_json.py          #   HTML(несколько) → merge → JSON
    ├── import_json_to_db.py         #   JSON → PostgreSQL + VOD sync + HLTB/IGDB enrich
    ├── import_igdb_releases.py      #   IGDB API → PostgreSQL (новые релизы)
    ├── sync_sheets.py               #   PostgreSQL → Google Sheets (все листы)
    └── enrich_descriptions_with_gpt.py # PostgreSQL → GPT → PostgreSQL (описания на русском)
```

### Data Flow Pipeline

```
TwitchTracker HTML ──► parse_stream_json ──► storage/streams.json ──┐
                       parse_games_json  ──► storage/games.json  ───┤
                                                                     │
IGDB API ──► import_igdb_releases ──► PostgreSQL (game_recommendations) │
                                                                     │
                          ┌──────────────────────────────────────────┘
                          ▼
            import_json_to_db.py
              │
              ├── sync_streams()           ← streams.json
              ├── sync_game_stats()        ← games.json
              ├── _sync_vods()             ← Twitch API (stream_recordings)
              ├── enrich_game_meta()       ← HLTB + IGDB
              └── compute_stream_genres()  ← по заголовкам
                          │
                          ▼
                   PostgreSQL
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
   enrich_descriptions_gpt    sync_sheets.py
   (GPT → short_description)    │
                                ├── sheets_games         → лист "ИГРЫ"
                                ├── sheets_streams       → лист "СТРИМЫ"
                                ├── sheets_releases      → лист "РЕЛИЗЫ"
                                ├── sheets_recommendations → лист "СОВЕТЫ"
                                ├── sheets_movies        → лист "ФИЛЬМЫ"
                                └── sheets_commands      → лист "КОМАНДЫ"
```

---

## 3. Слой Consumers (Бот и runtime-сервисы)

```
bot.py ───── точка входа
│
└── core/
    ├── bot.py                     # TwitchIO Bot: IRC, EventSub, kill-switch (!отбой/!старт)
    ├── context.py                 # SafeContext: цензура исходящих сообщений
    └── registry.py                # Загрузка всех команд (импорт + bot.add_command)

commands/                          # Обработчики чат-команд
  ├── ... (все команды)

services/                          # Бизнес-логика, вызываемая из команд и EventSub
  ├── command_registry.py           # Реестр команд (COMMANDS_INFO, нормализация доступа)
  ├── deferred_service.py           # RecommendationSheetsSyncScheduler (debounced sync)
  ├── eventsub_service.py           # EventSub WebSocket: raid, shoutout, channel.update
  ├── runtime.py                    # BOT_ENABLED flag (kill-switch)
  ├── chat_service.py               # Логика чата (сообщения о смене игры)
  ├── ... (остальные сервисы)

runtime/                           # Сбор live-метрик стрима
  ├── collector.py                 # Оркестратор: жизненный цикл сессии, обработка событий
  ├── repository.py                # PostgreSQL-слой: сессии, сэмплы, бакеты, финализация
  ├── aggregation_jobs.py          # Очередь/воркер отложенного пересчёта game_stats
  ├── session.py                   # Структуры данных (TypedDict) для сессии
  ├── sampler.py                   # Сбор данных (Twitch API: live stream, followers)
  ├── metrics.py                   # Вычисление метрик (viewer count, сегменты игр)
  └── utils.py                     # Вспомогательные чистые функции (даты, etc.)
```

---

## 4. База данных (PostgreSQL)

Стек: `SQLAlchemy 2.0` (async) + `asyncpg` + `Alembic` для миграций.

### Основные домены

```
CORE DOMAIN
───────────────────────────────────────────────────────────────────────
games                  streams                 users
┌──────────────┐      ┌──────────────┐        ┌──────────────┐
│ id (PK)      │      │ id (PK)      │        │ id (PK)      │
│ name (UQ)    │      │ external_id  │        │ twitch_user_id│
│ slug (UQ)    │      │ started_at   │        │ login (UQ)   │
│ game_type    │      │ ended_at     │        │ display_name │
│ parent_game_id│     │ duration_min │        │ is_streamer  │
│ franchise_id │      │ avg_viewers  │        │ is_admin     │
│ created_at   │      │ max_viewers  │        │ is_trusted   │
│ updated_at   │      │ followers_   │        │ duels_*      │
└──────┬───────┘      │  gained      │        │ last_seen_at │
       │              │ views_gained │        └──────┬───────┘
       │              │ title        │               │
       │              │ created_at   │        streamers_on_stream
       │              │ updated_at   │        ┌──────────────┐
       │              └──────┬───────┘        │ stream_id    │
       │                     │                │ streamer_id  │
       │              stream_games            │ role         │
       │              ┌──────────────┐        └──────────────┘
       │              │ id (PK)      │
       ├──aliases────►│ stream_id    │
       │              │ game_id      │        streamer_games
       │              │ position     │        ┌──────────────┐
       │              │ started_at   │        │ streamer_id  │
       │              │ ended_at     │        │ game_id      │
       │              │ duration_min │        │ interested   │
       │              │ avg_viewers  │        │ liked        │
       │              │ peak_viewers │        │ completed    │
       │              └──────────────┘        └──────────────┘
       │
       ├──game_genres──► genres (id, name, slug)
       │
       └──game_platforms──► platforms (id, name, slug)

EXTERNAL METADATA                RELATIONS
───────────────────────────────────────────────────────────────────────
game_metadata_igdb               stream_recordings
┌──────────────┐                 ┌──────────────┐
│ game_id (PK) │                 │ id (PK)      │
│ igdb_id (UQ) │                 │ stream_id    │
│ release_date │                 │ source       │
│ steam_url    │                 │ url          │
│ igdb_score   │                 │ duration_min │
│ description_ │                 │ recorded_at  │
│  en/ru       │                 └──────────────┘
│ cover_url    │
│ raw_payload  │                 game_recommendations
│ synced_at    │                 ┌──────────────┐
└──────────────┘                 │ user_id (PK) │
                                 │ game_id (PK) │
game_metadata_hltb               │ note         │
┌──────────────┐                 │ created_at   │
│ game_id (PK) │                 └──────────────┘
│ hltb_* hours │
│ review_count │                 game_aliases
│ synced_at    │                 ┌──────────────┐
└──────────────┘                 │ id (PK)      │
                                 │ game_id      │
game_stats                       │ alias        │
┌──────────────┐                 │ normalized_  │
│ game_id (PK) │                 │  alias (UQ)  │
│ streamed_hrs │                 │ is_primary   │
│ avg/max_view │                 │ source       │
│ streams_count│                 └──────────────┘
│ last_stream  │
│ synced_at    │
└──────────────┘
```

### Полный список таблиц (40+)

| Домен | Таблицы |
|-------|---------|
| Core | `games`, `streams`, `stream_titles`, `users`, `user_profiles`, `games_franchises`, `duels` |
| Duels | `duels_franchises`, `duels_characters`, `duels_character_versions`, `duels_abilities`, `duels_version_abilities`, `duels_scenarios`, `duels_scenario_usage` |
| Relations | `stream_games`, `stream_recordings`, `streamers_on_stream`, `streamer_games`, `game_recommendations`, `game_genres`, `game_platforms` |
| External metadata | `game_metadata_igdb`, `game_metadata_hltb`, `game_stats`, `game_aliases` |
| Supporting | `genres`, `platforms` |
| Clips | `clips`, `clip_tags` |
| Calendar | `calendar_days`, `holidays`, `famous_persons` |
| Bot | `bot_commands`, `bot_command_aliases`, `command_usage_logs` |
| Chat | `chat_messages`, `stream_chat_participants`, `vip_history` |
| Auth | `twitch_authorizations`, `twitch_streamer_authorizations`, `web_sessions`, `user_restrictions`, `moderation_audit` |
| Rewards | `twitch_rewards`, `twitch_reward_redemptions` |
| VIP theft | `services/vip_steal_service.py`, `vip_steal_settings`, `vip_steal_pool_entries`, `vip_steal_attempts` |
| Analytics | `stream_runtime_sessions`, `stream_runtime_samples`, `stream_runtime_buckets`, `stream_stats_jobs` |
| History | `stats_change_batches`, `stats_change_log` |
| Telegram | `telegram_announcements`, `telegram_announcement_vods`, `telegram_post_edit_settings`, `telegram_post_edit_operations` |

Runtime-коллектор пишет сессии, сэмплы и бакеты в PostgreSQL. `streams`,
`stream_titles` и `stream_games` — источник детализации; `game_stats`
пересчитывается из них идемпотентно, а `avg_viewers` / `followers_per_hour`
остаются за TwitchTracker.

### Миграции

Схема управляется через `Alembic`. Текущие миграции в `alembic/versions/`:
- `0001_initial_schema` — полная начальная схема
- `0002_add_genre_platform_abbreviation` — аббревиатуры жанров/платформ
- `0003_update_hltb_metadata` — расширенные поля HLTB
- `0004_add_stream_titles` — заголовки стримов
- `0005_add_bot_commands_flags` — флаги команд бота
- `0006_user_profiles` — `user_profiles`, перенос изменяемых данных пользователя
- `0007_game_stats_duration_minutes_merge_duplicate_games` — минуты в статистике игр, слияние дубликатов
- `0008_add_telegram_announcements` — Telegram-анонсы
- `0009_add_telegram_custom_emoji_id` — кастомные emoji в анонсах
- `0010_add_telegram_announcement_link_urls` — ссылки на VOD в анонсах
- `0011_streamer_authorizations` — отдельные токены стримера
- `0012_post_stream_editing` — задачи/операции правки Telegram-постов
- `0013_post_edit_restore` — восстановление исходного текста
- `0014_roles_permissions` — роли, capability, ограничения пользователей, аудит
- `0015_drop_plaintext_twitch_tokens` — только зашифрованные токены
- `0016_drop_legacy_user_permissions` — удаление старых permission-флагов
- `0017_runtime_self_collection` — runtime-сессии/сэмплы/бакеты, очередь агрегации, провенанс
- `0018_stats_history` — батчи и построчный лог изменений статистики
- `0019_chat_and_command_logs` — чат, команды, присутствие на стриме
- `0020_stream_recordings_registry` — единый реестр VOD
- `0021_drop_telegram_custom_emoji_id` — удаление legacy custom emoji id и сохранённых значений
- `0022_game_metadata_twitchtracker` — сводные метрики TwitchTracker отдельно от `game_stats`
- `0023_game_twitch_categories` — Twitch category ID → каноническая игра

```bash
# Применить все миграции
alembic upgrade head

# Создать новую миграцию
alembic revision --autogenerate -m "description"

# Откатить одну миграцию
alembic downgrade -1
```

---

## 5. Data Flow runtime (EventSub live-сбор)

```
Twitch EventSub WebSocket
       │
       ├── channel.update ──────────────────────────► eventsub_service
       │     (смена игры/тайтла)                         │
       │                                                ├──► runtime.Collector.handle_channel_update()
       │                                                │     (game_segments, title_history)
       │                                                └──► announce_game_change() (чат)
       │
       ├── stream.online ─────────────────────────────► eventsub_service
       │     (стрим начался)                              │
       │                                                └──► runtime.Collector.start_session()
       │
       ├── stream.offline ────────────────────────────► eventsub_service
       │                                                └──► runtime.Collector.finalize_session()
       │
       ├── channel.follow.v2 ─────────────────────────► eventsub_service
       │                                                └──► runtime.Collector.handle_follow()
       │
       ├── channel.chat.message ──────────────────────► event_message
       │                                                └──► ChatLogService.enqueue_message()
       │
       └── ... (raid, shoutout, успешные команды)

runtime.Collector
  ├── sampling_loop()              каждые N секунд
  │    ├── runtime.Sampler.fetch_live_stream()     Twitch API (viewers, title, game)
  │    ├── runtime.Sampler.fetch_followers_count() Twitch API (total followers)
  │    ├── runtime.repository.insert_sample()      stream_runtime_samples/buckets
  │    └── runtime.Metrics.recalculate_all_metrics()
  │
  ├── active session   ► stream_runtime_sessions (status=collecting)
   └── stream.offline   ► finalize_session()
                          ├── streams / stream_titles / stream_games
                          └── stream_stats_jobs (check_at = ended_at + 660s)

 При смене категории:
   Twitch category ID ──► Helix /games?id=... ──► igdb_id ──► IGDB по ID
                                              └── fallback по имени, если ID нет
   game_twitch_categories хранит историю соответствий category ID → game_id.

StatsAggregationWorker (в процессе бота)
  └── claim_due() ──► recompute_stream_game_stats()
                       ├── game_stats (идемпотентно из stream_games)
                       └── stats_change_batches / stats_change_log

ChatLogService (в процессе бота)
  └── flush_events() ──► chat_messages + stream_chat_participants
                          + command_usage_logs (successful commands only)
```

- Идентичность стрима: `streams.external_id`; при реконнекте сессия
  переиспользуется, `external_id` не перезаписывается.
- `game_segments`, `title_history` восстанавливаются из сэмплов на финализации —
  отдельного JSON-состояния нет.
- Runtime пересчитывает зрительские и follower-метрики из своей детализации;
  сводные значения games-page TwitchTracker хранятся отдельно для сверки.
- Чат и команды логируются только для `TWITCH_PRIMARY_CHANNEL` (Tabula).

---

## 6. Ключевые архитектурные решения

| Решение | Где реализовано |
|---|---|
| **Pipeline как CLI** | Все оркестраторы — `python -m pipeline.orchestrator.*`. Нет встроенного планировщика |
| **Резервная выгрузка в Sheets** | `sync_sheets.py` заменяет строки шести листов данными PostgreSQL. Синхронизация читает метаданные листов для записи и оформления |
| **Sliding-window rate limiter** | `_SlidingWindowRateLimiter` в `pipeline/ingest/igdb_api.py`, [разделение лимита IGDB между процессами](DATA_SOURCES.md#igdb) |
| **Debounced sheets sync** | `RecommendationSheetsSyncScheduler` (15s debounce после `!рек`) |
| **Kill-switch** | `runtime.BOT_ENABLED` — блокирует все команды кроме `!старт` |
| **VOD matching** | `streams_transform.py` — по дате ±1 день + пересечение title |
| **Game segments** | `runtime.Collector` — сегменты игр внутри стрима с метриками |
| **Self-collected stats** | `runtime/repository.py` — сессии/сэмплы в PostgreSQL, `streams`/`stream_games` как источник детализации |
| **Category-to-IGDB matching** | Runtime: Twitch Helix `igdb_id` → точный IGDB lookup; name fallback при отсутствии ID, неигровые категории пропускаются |
| **Idempotent game_stats** | `services/stats_aggregation_service.py` — пересчёт из `stream_games`, без аддитивных инкрементов |
| **Deferred aggregation** | `stream_stats_jobs` + `runtime/aggregation_jobs.py` — TT успевает записать avg/followers |
| **Stats history & rollback** | `services/stats_history.py` + `pipeline/orchestrator/rollback_stats.py` |
| **Chat log** | `services/chat_log_service.py` — батчи, дедуп по `twitch_message_id`, только основной канал |

---

## 7. Известные узкие места

```
Проблема                              Где                    План
─────────────────────────────────────────────────────────────────────────
Циркулярные зависимости               pipeline ↔ services    Выделить shared/core
Конфиг — плоские глобальные переменные config/settings.py    pydantic-settings
Нет тестов                            Весь проект            tests/ покрывают backend/authz/telegram и чистую логику runtime
Ручной ввод данных только в Sheets    Sheets UI              Веб-приложение backend/ + frontend/
```

Тесты покрывают backend API/схемы/репозитории, authz, Telegram и чистую логику
runtime (метрики, история, очередь задач, чат). Запросы к PostgreSQL и ETL
по-прежнему проверяются вручную.

---

## 8. Веб-бэкенд (FastAPI)

Отдельное приложение `FastAPI` в пакете `backend/`, которое постепенно заменяет
`Google Sheets` как UI. Работает с той же `PostgreSQL`, не зависит от
`pipeline/delivery` (читает данные своими репозиториями).

```
backend/
├── main.py            точка входа: uvicorn backend.main:app
├── app.py             create_app(): CORS, обработчики ошибок, routers, lifespan
├── config.py          BackendSettings (pydantic-settings, префикс BACKEND_*)
├── deps.py            get_session, get_current_user, роли, CSRF
├── schemas/           Pydantic DTO (in/out)
├── repositories/      read/write-слой (games/streams/releases/recommendations/hltb/telegram)
├── routers/           health, auth, games, streams, releases, recommendations,
│                      hltb, meta, users, admin, telegram_post_edit
└── security/          cookie-сессии, CSRF, OAuth state, cleanup
```

- API под префиксом `/api/v1`; документация — `/docs`.
- Авторизация: Twitch OAuth (Authorization Code) → cookie-сессия в
  `web_sessions`; CSRF через double-submit (`backend_csrf_token` +
  `X-CSRF-Token`).
- Write-путь рекомендаций переиспользует `services/recommendations_service.py`.
- Админские операции проверяют capability через `services/authz_service.py`
  и пишут `moderation_audit`.
- Фоновая задача в `lifespan` чистит истёкшие `web_sessions`.
- В Compose API на порту 8001 и бот зависят от успешного завершения
  `migrate`. Все три процесса используют один образ. Порядок обновления
  описан в [инструкции по деплою](DEPLOYMENT.md).

Контракт и примеры — [API.md](API.md).

---

## 9. Фронтенд (React)

`frontend/` — SPA на React 19, TypeScript, Vite и Tailwind 4. Ходит в API через
Vite proxy `/api` с `withCredentials: true`, CSRF-токен берёт из cookie.

```
frontend/src/
├── api/          axios-клиент, сгенерированные типы OpenAPI
├── components/   общие UI-компоненты
├── pages/        страницы разделов
├── config/nav.ts навигация и акценты разделов
└── index.css     дизайн-токены и палитра
```

Роуты: игры, стримы, релизы, рекомендации, HLTB, админка (пользователи,
аудит, Telegram). Подробности — [FRONTEND.md](FRONTEND.md).

---

## 10. Telegram post-stream

`telegram/` — отдельный aiogram-сервис, запускаемый вместе с ботом:

```
channel_post ──► handlers ──► telegram_announcements
stream.offline ──► TelegramService.on_stream_ended ──► vod job (check_at)
poller ──► Twitch Helix VOD ──► edit_message_text/caption ──► operation log
```

- Анонс ищется по ссылке на канал в окне до/после стрима, с rebind после
  рестарта трансляции.
- Правка идемпотентна: `telegram_post_edit_operations` хранит before/after,
  поддерживает undo/restore.
- Ручная правка поста стримером блокирует автоматику (`skipped`).

Подробно — [TELEGRAM.md](TELEGRAM.md).

## Совместная нагрузка на CPU, память и PostgreSQL

Отдельный тест `tests/integration/benchmark_mixed.py` запускается вручную.
Для него нужны тестовые зависимости, дополнительный пакет `psutil` и
`TEST_PG_BIN` с путём к каталогу bin PostgreSQL. Запускать в чистой копии
без рабочих секретов. Тест создаёт временный кластер и применяет миграции.

```shell
python -m tests.integration.benchmark_mixed --single-cpu
python -m tests.integration.benchmark_mixed --two-cpus
python -m pytest tests/integration/benchmark_mixed.py -s -q
```

Первые две команды ограничивают число доступных логических процессоров
на системах с поддержкой CPU affinity. Третья использует доступные ядра.
Три прогретых процесса обслуживают запросы к каталогу FastAPI через ASGI,
вызовы сервисов команд игр и стримов, а также запись ETL. Тест не запускает
бота, фоновые службы FastAPI и отправку сообщений. Сначала каждый компонент
получает нагрузку отдельно, затем все вместе при обычном и удвоенном потоке.
После пика повторяется обычный поток.

В строках `LOAD` указаны среднее число занятых ядер (`cores`), максимум
средней загрузки за интервалы от секунды (`peak`), пики памяти в МиБ
(`mib`), время выполнения (`p95_ms`) и задержка планового старта (`lag_ms`).
На Windows измеряются private bytes, на Linux сумма RSS повторно учитывает
общие страницы. В `pg.sessions` входят свободные соединения всех трёх пулов,
соединение наблюдателя исключено. `pool` показывает максимум одновременно
выданных соединений конкретного процесса. Пики отдельных процессов могут
приходиться на разное время. Опрос каждые ~50 мс может пропустить короткие
запросы и блокировки. После каждой фазы проверяется возврат соединений
и отсутствие незакрытых транзакций.

## Границы сервисов и адаптеров

- Роуты OAuth остаются в backend. Пакет `services/twitch/` содержит
  клиент OAuth, шифрование и ротацию токенов, клиент Helix для VIP и наград.
  Бот и API используют одни настройки из `config/web.py`. Старое имя
  `backend.config` экспортирует тот же кешированный провайдер.
- Сервисы не импортируют HTTP-приложение и CLI. Воркер VOD и команда
  `pipeline.orchestrator.sync_vods` вызывают `services.vod_archive.run`.
  Проверка активного эфира для фоновых задач находится в `runtime/queries.py`.
- Репозиторий итогов года возвращает данные без сетевых запросов.
  Маршрут освобождает сессию перед поиском аватаров и проверкой клипов.
  При недоступности Twitch сохраняются локальные аватары. Для клипов API
  возвращает 503, чтобы клиент мог повторить только этот запрос.
