# База данных

Основная СУБД — **PostgreSQL**. Подключение задаётся `DATABASE_URL` в формате
`postgresql+asyncpg://user:password@host:5432/db`. ORM — SQLAlchemy 2 async,
сессии — `database.db.AsyncSessionLocal`, модели — `database/models.py`
(единый файл). Схема управляется Alembic.

## Конвенции

- Новые таблицы и поля — только новой миграцией в `alembic/versions/`.
  Применённые миграции не редактировать.
- Перед миграцией проверяй автогенерацию:
  `.venv\Scripts\python.exe -m alembic revision --autogenerate -m "..."`.
- Применить миграции: `.venv\Scripts\python.exe -m alembic upgrade head`.
  В Docker Compose это делает сервис `migrate` перед стартом бота и API.
- После обновления тестовой базы выполните `.venv\Scripts\python.exe -m alembic check`.
  Команда сравнивает мигрированную схему с ORM, включая серверные значения
  по умолчанию. Файл миграции при этом не создаётся. При расхождении проверьте
  назначение колонки, индекса или ограничения до применения автогенерации.
- `alembic/env.py` берёт URL из `DATABASE_URL`; `sqlalchemy.url` в `alembic.ini`
  — только fallback.
- Даты и время в БД — naive UTC (`TIMESTAMP WITHOUT TIME ZONE`). Локальное
  время рассчитывается на фронтенде/в отображении.
- TwitchTracker показывает время канала без зоны, поэтому все его
  timestamp-поля конвертируются в UTC через `utils/time_utils.py` по
  `TWITCHTRACKER_TIMEZONE` (по умолчанию `Europe/Moscow`). Исключения:
  `parse_stream_date` и `game_stats.last_stream` — это дата-ключ и дата без
  времени, сдвиг пояса к ним не применяется. Уже накопленные строки
  нормализуются разово: `python -m pipeline.orchestrator.normalize_time --apply`
  (без `--apply` — dry-run; runtime-стримы пропускаются).
- Деньги/часы не хранить строками; часы в API — `float` с одним знаком,
  минуты — `int`.
- Legacy SQLite (`storage/streams.db`) не использовать для новой логики.

## Домены и таблицы

### Игры, стримы, статистика

| Таблица | Назначение |
|---|---|
| `games` | игры: `id`, `name` (unique), `slug`, `game_type`, `parent_game_id`, `franchise_id`, timestamps |
| `game_aliases` | альтернативные названия игр (`alias`, `normalized_alias`, `is_primary`, `source`) |
| `game_twitch_categories` | crosswalk Twitch category ID → canonical `game_id`; поддерживает переименования и несколько ID, не смешивая совпадающие названия |
| `games_franchises` | франшизы |
| `genres`, `platforms`, `game_genres`, `game_platforms` | справочники и M2M-связи |
| `game_metadata_igdb` | IGDB-метаданные: `igdb_id`, дата релиза, оценки, описания и `raw_payload`; обложки находятся в медиатеке |
| `game_metadata_hltb` | Времена прохождения HLTB. `games.hltb_last_refresh_attempt_at` ограничивает частоту проверок, включая игры, для которых HLTB ещё не вернул результат. |
| `data_sync_schedules` | Срок и резерв задания, последний успех, состояние повторов и отметка агрегации, включённой в выгрузку Sheets. |
| `game_metadata_twitchtracker` | последняя импортированная сводка игры со страницы игр TT: rank, hours, avg/max viewers, followers/hour, last stream; исходные метрики отделены от вычисляемых |
| `game_stats` | производные агрегаты по игре: минуты, streams count, last stream, max/средние зрители и followers/hour; строятся из `stream_games` / `streams`, если детализация полная |
| `streams` | стримы: `external_id` (unique), title, `started_at`, `ended_at`, `duration_minutes`, viewers, followers/views gained; заполняется runtime и TT |
| `stream_titles` | история смены названий стрима |
| `stream_games` | игры внутри стрима: порядок, интервал, минуты, зрители, подписчики; источник детализации для `game_stats` |
| `stream_recordings` | единый реестр записей/VOD: `stream_id`, `source`, `url`, `twitch_stream_id` (broadcast id), `twitch_video_id`, `title`, `views_count`, `duration_minutes`, `recorded_at`, `is_available`; превью хранится в медиатеке и выбирается по приоритету manual → Telegram → Twitch |
| `streamers_on_stream` | M2M `streams` ↔ `users` (кто участвовал) |
| `streamer_games` | M2M стример ↔ игра (интерес/статус) |
| `game_recommendations` | рекомендации игр пользователями |

### Пользователи, права, модерация

| Таблица | Назначение |
|---|---|
| `users` | Twitch-пользователи: `twitch_user_id`, `role`, `is_streamer` (Twitch-партнёр, не staff), duels-статистика |
| `nickname_styles` | кеш по Twitch ID. Содержит цвет и время наблюдения, статичный стиль 7TV и срок следующей проверки. Хранит текущее оформление без истории изменений |
| `user_profiles` | снапшоты профиля (login, display_name, avatar, first/last seen, `is_current`) |
| `user_restrictions` | Twitch ban / service ban: `kind`, `channel`, `source`, сроки, кто выдал |
| `moderation_audit` | аудит модераторских действий |
| `twitch_authorizations` | зашифрованные OAuth-токены обычного пользователя |
| `twitch_streamer_authorizations` | зашифрованные токены стримера с расширенными scopes |
| `web_sessions` | серверные веб-сессии: `token_hash`, `csrf_hash`, TTL |
| `twitch_rewards`, `twitch_reward_redemptions` | награды канала и их активации |
| `vip_history` | история VIP-статусов |
| `vip_steal_settings` | настройки механики «Воровство випок» и состояние переключателя |
| `vip_steal_pool_entries` | только VIP, выданные этой механикой; обычные VIP сюда не попадают |
| `vip_ownership` | исключительное право механики управлять VIP на канале, включая незавершённые операции |
| `vip_steal_attempts` | устойчивая очередь активаций и результатов попыток |
| `seventv_events` | добавления, удаления и переименования 7TV. Ключ — Twitch ID канала и ID события, даты в UTC. Записи сохраняются после выхода из публичной ленты |
| `seventv_switches` | смены активного набора 7TV. Для каждого события хранятся время UTC, ID предыдущего и нового наборов |
| `seventv_sync` | время проверки и полного обхода, резерв синхронизации канала, ID событий первой страницы и статус ошибки |
| `seventv_redemptions` | очередь активаций награды за добавление смайлика |
| `chat_messages` | сообщения основного канала: `twitch_message_id` (unique), `user_id`, `streamer_id`, `stream_id`, текст, `is_command`, `reply_parent_message_id`, `deleted_at`; хранятся бессрочно |
| `stream_chat_participants` | присутствие на стриме: `stream_id` + `user_id`, первый/последний message, счётчик сообщений |

`users.role` ограничен CHECK-ом: `owner`, `streamer`, `admin`, `editor`,
`user`. Роли и capability описаны в `services/authz_service.py`.

### Общий реестр VIP

Ключ `(broadcaster_id, twitch_id)` состоит из Twitch ID канала и зрителя.
Пара `(source, reference)` указывает на конкретную выдачу. Реестр хранит
право управления, наличие значка отдельно проверяется в Twitch.

| Источник | Что означает reference |
|---|---|
| `lotto` | ID выигрышного билета до истечения срока или перехода на ручное управление |
| `pool` | ID действующей записи пула |
| `pool_attempt` | ID заявки получателя на время покупки или кражи |
| `pool_swap` | ID той же заявки на стороне прежнего владельца при краже |
| `conflict` | Перечень пересекающихся старых записей. Автоматическое снятие запрещено |

Перед переходом на `0050` остановите прежние версии бота и API. Миграция
переносит незакрытые призы и записи пула, резервирует получателей заявок
`applying` и `needs_review`. До запуска проверьте конфликты и старые спорные
кражи. Для последних прежняя схема не фиксировала, у кого пытались снять VIP.
Проверьте также билеты без ID канала, они не получат автоматического права
снятия. Откат удаляет реестр, в том числе резервы незавершённых передач.

Для сверки выполните запросы только на чтение.

```sql
SELECT broadcaster_id, twitch_id, source, reference
FROM vip_ownership WHERE source IN ('conflict', 'pool_attempt', 'pool_swap');

SELECT id, status, user_id, redemption_id, error_message
FROM vip_steal_attempts WHERE status IN ('needs_review', 'applying');

SELECT id, twitch_id, vip_status FROM lotto_tickets
WHERE broadcaster_id IS NULL AND vip_status IN ('active','review','checking','pending','removing');
```

Для спорной передачи сверьте обе роли, историю награды и фактическое
списание баллов. До сверки оставьте резервы на месте. Исправление пула
требует согласованного обновления заявки, активации, истории, записей пула
и реестра в одной транзакции с остановленными обработчиками. Не переводите
спорную заявку в `queued`. Действия ведущего для лото описаны ниже.

### Восстановление заявок VIP и 7TV

Обработчики используют `FOR UPDATE SKIP LOCKED`. После сбоя они проверяют
брошенные заявки при следующих проходах очереди. Порог составляет 10 минут
от `processing_started_at`. Занятые другим обработчиком строки пропускаются.

- До начала действия заявку можно взять повторно. После выдачи VIP или
  добавления смайлика обработчик сохраняет результат в БД до подтверждения
  награды в Twitch. Если результат уже сохранён, повторяется только подтверждение.
- Для VIP состояния `refunding` и `retry_refund` разрешают только отмену
  активации. Повторный бросок, штраф и выдача исключены.
- При сбое подтверждения штрафа `retry_timeout` и `confirming_timeout`
  позволяют повторить подтверждение без нового таймаута и броска шанса.
- Если процесс прервался в фазе `applying`, результат внешнего действия
  может быть неизвестен. Заявка получает `needs_review`, в журнал попадают
  таблица и ID. Для проверки сопоставьте активацию награды в Twitch,
  текущее состояние VIP или набора 7TV и локальную запись пула.
  Автоматический повтор такой заявки отключён во избежание двойного действия.

### Команды и контент

| Таблица | Назначение |
|---|---|
| `bot_commands` | реестр команд: краткое description, подробные `details`/`examples`, минимальный `access_level`, `is_visible`, `is_active`, `bot_name` |
| `bot_command_aliases` | алиасы команд |
| `command_usage_logs` | статистика использования команд: `stream_id`, `invoked_name` (фактический алиас), `twitch_message_id`, `created_at` |
| `calendar_days` | календарные даты (`day`, `month`, `day_of_year`) |
| `holidays` | праздники, привязанные к `calendar_days`; заполняются `database/sync_holidays.py` из `storage/holidays.json` |
| `famous_persons` | известные люди, привязанные к `calendar_days` |
| `clips`, `clip_tags` | клипы и теги; `views_count`, thumbnail, Twitch VOD ID, автор, игра и привязка к стриму используются в медиакаталоге |
| `clip_sync_state` | устойчивые контрольные точки инкрементальной синхронизации новых клипов и обновления метрик |
| `clip_sync_jobs` | отложенная повторная сверка клипов по стриму после завершения эфира |
| `media_assets` | ссылки и файлы изображений, MIME-тип, размер, checksum и источник; файлы лежат в постоянном `MEDIA_STORAGE_DIR` |
| `game_media_assets` | изображения игр с ролью и источником (IGDB или ручное назначение) |
| `stream_recording_media` | превью записей (ручное, Telegram-анонс, Twitch) |
| `telegram_announcement_media` | фото, прикреплённые к Telegram-анонсам |
| `social_links` | редактируемые ссылки канала с описанием и ссылкой на asset-иконку |

### Runtime live-метрики

| Таблица | Назначение |
|---|---|
| `stream_runtime_sessions` | одна сессия сбора на строку `streams` (`stream_id` unique), `twitch_stream_id`, статус, `started_at/ended_at`, `last_sample_at`, `samples_count` |
| `stream_runtime_samples` | сырые сэмплы: `sampled_at`, viewers, followers, title, category; unique `(stream_id, sampled_at)` |
| `stream_runtime_buckets` | агрегаты по 10-минутным интервалам: `bucket_start/end`, avg/max viewers, followers gained |
| `stream_stats_jobs` | очередь отложенной агрегации: `check_at`, статус, attempts, `locked_by/locked_at` |
| `catalog_import_lease` | резерв сетевого импорта, одна строка с id 1, UUID владельца и сроком действия в UTC |
| `stats_change_batches` | батч изменений статистики: источник (`runtime`, `twitchtracker`, `manual`, `rollback`), стрим, статус, `meta` |
| `stats_change_log` | построчные изменения: entity, `field`, `old_value`, `new_value`; база для отката |

Сборщик — `runtime/collector.py`; сессии, сэмплы и бакеты пишутся в PostgreSQL
через `runtime/repository.py`, JSON-файлы больше не являются источником истины.
Интервал — `STREAM_RUNTIME_SAMPLE_SECONDS` (по умолчанию 60 с).

Каждая задача пересчёта выполняется в отдельной транзакции. Захват через
`FOR UPDATE SKIP LOCKED` действует до завершения записи агрегатов и истории.
При занятом ключе массового импорта или отмене захват откатывается без расхода
попытки. При ошибке расчёта воркер откатывает изменения до SAVEPOINT и
планирует повтор. После восьмой ошибки задача и сессия получают статус
`failed`. Подробнее в [описании конкурирующих импортов](DATA_SOURCES.md#одновременные-импорты-каталога).

При финализации runtime записывает `streams`, `stream_titles` и `stream_games`,
затем ставит задачу в `stream_stats_jobs` с `check_at = ended_at + 660 с`
(`STREAM_STATS_AGGREGATION_DELAY_SECONDS`). Воркер в процессе бота
(`runtime/aggregation_jobs.py`) пересчитывает `game_stats` идемпотентно:
`duration_minutes`, `streams_count`, `last_stream`, `max_viewers` выводятся из
`stream_games` / `streams`. Среднее число зрителей считается взвешенно по
длительности категории; followers/hour — как сумма followers, делённая на
часы категории. Если детализация неполная, рассчитанные rates не заменяют
текущее значение. Исходные сводные поля TT хранятся отдельно в
`game_metadata_twitchtracker`; расхождения сохраняются в
`stats_change_batches.meta["tt_divergence"]`.

При обнаружении новой runtime-категории Twitch ID запрашивается через Helix
`GET /helix/games?id=...`. Если Twitch возвращает `igdb_id`, IGDB-запрос
выполняется по точному ID; поиск по названию остаётся fallback, когда прямой
ID недоступен. Для неигровых категорий (например, Just Chatting) IGDB lookup
пропускается. Соответствия категорий хранятся в `game_twitch_categories`;
конфликтующая уже сохранённая привязка автоматически не меняется.

У legacy-стримов TwitchTracker поля `stream_games.duration_minutes` и
`peak_viewers` могут быть пустыми: раньше в `game_stats` писался только
агрегат. Пересчёт трактует такие строки как «нет данных», а не ноль: минуты
игры сохраняются, максимальные зрители не уменьшаются (`--drift` такие
расхождения по минутам не показывает). После бэкфилла детализации агрегат
пересчитывается полностью.

Чат и команды основного канала (`TWITCH_PRIMARY_CHANNEL`) пишутся через
`services/chat_log_service.py`: сообщения — батчами с дедупом по
`twitch_message_id`, успешные вызовы команд — в `command_usage_logs`. Остальные
каналы из `TWITCH_CHANNELS` используются только для проверок команд.

Ручные операции:

```bash
# догнать очередь отложенной агрегации
python -m pipeline.orchestrator.aggregate_streams --due

# пересчитать один стрим / все игры / только показать расхождения
python -m pipeline.orchestrator.aggregate_streams --stream 123
python -m pipeline.orchestrator.aggregate_streams --all
python -m pipeline.orchestrator.aggregate_streams --drift

# откатить батч истории или все применённые батчи стрима
python -m pipeline.orchestrator.rollback_stats --batch 42
python -m pipeline.orchestrator.rollback_stats --stream 123
```

### Дуэли

`duels`, `duels_franchises`, `duels_characters`, `duels_character_versions`,
`duels_abilities`, `duels_scenarios`, `duels_scenario_usage`,
`duels_version_abilities` — игровая механика дуэлей (модели и версии
персонажей, способности, сценарии).

### Telegram

| Таблица | Назначение |
|---|---|
| `telegram_announcements` | найденные посты-анонсы: chat/message id, снапшоты текста и entities, статус |
| `telegram_announcement_vods` | задача поиска VOD: stream/broadcast id, `stream_db_id`, `recording_id`, `check_at`, attempts, статус, applied/undo/restore; сам URL не хранится — только ссылка на `stream_recordings` |
| `telegram_post_edit_settings` | шаблон правки поста (header/item/separator/footer, delay) |
| `telegram_post_edit_operations` | журнал публикаций, отмен, восстановления, конфликтов и сверок с инициатором и снимками правок |

Миграция `0039` добавляет `claim_id`, `claimed_at` и `requested_by_user_id`
в `telegram_announcement_vods`. Частичный уникальный индекс
`uq_telegram_claimed_post` ограничивает число активных исполнителей на анонс.
NULL в `announcement_id` допускает независимый сбор записей без поста.
Перед обновлением остановите старый поллер. Он не проверяет идентификатор захвата.

Подробности — `docs/TELEGRAM.md`.

### Теги стрима

При импорте и финализации эфира `services/stream_tags.py` собирает жанры
текущих игр и теги «Общение», IRL и «Кооп». Изменение участников в API
вызывает тот же пересчёт. Изменение жанров игры отражается при следующей
синхронизации стрима. В одной транзакции обработчик блокирует строку
стрима и обновляет изменившиеся связи в `stream_tags`. Отсюда читают
список, карточка, фильтры и выгрузка.

В `stream_tag_overrides` решение `include` сохраняет добавленный тег,
`exclude` запрещает его автоматическое возвращение. Без решения тег следует
исходным данным. Сохранение других тегов не закрепляет весь набор.
В редакторе можно вернуть автоматический выбор отдельно для каждого тега.

Перед переходом остановите прежние процессы записи. Миграция `0040`
помечает все существующие связи как `legacy` и сохраняет их до решения
редактора. Удаления до миграции восстановить по базе нельзя. После миграции
до первого импорта можно сверить расхождения в режиме только чтения.

```powershell
python -m pipeline.orchestrator.audit_stream_tags
```

Каждая строка JSON содержит `stream_id`, сохранённые связи вне текущего
расчёта (`legacy_only`) и недостающие автоматические теги (`automatic_only`).
Последние могут появиться при пересчёте. Явные исключения туда не попадают.
Откат до 0039 оставляет видимые связи, но удаляет решения и исключения.

## Миграции

История миграций в `alembic/versions/`:

- `0001` — начальная схема;
- `0002` — аббревиатуры жанров/платформ;
- `0003` — поля HLTB;
- `0004` — `stream_titles`;
- `0005` — флаги `bot_commands`;
- `0006` — `user_profiles`;
- `0007` — `duration_minutes` в stats и слияние дублей игр;
- `0008`–`0010` — Telegram-анонсы, исторически добавленная поддержка custom emoji, ссылки (колонка удалена в `0021`);
- `0011` — `twitch_streamer_authorizations`;
- `0012` — post-stream editing;
- `0013` — restore после правки поста;
- `0014` — роли и permissions;
- `0015` — удаление plaintext Twitch-токенов;
- `0016` — удаление legacy `user_permissions`;
- `0017` — runtime-сессии, сэмплы, бакеты, очередь `stream_stats_jobs`, провенанс `game_stats`;
- `0018` — история изменений (`stats_change_batches`, `stats_change_log`);
- `0019` — чат, команды и присутствие (`chat_messages`, `command_usage_logs`, `stream_chat_participants`);
- `0020` — `stream_recordings` как единственный реестр VOD: `twitch_stream_id`/`twitch_video_id`/`is_available`, перенос ссылок из `telegram_announcement_vods` и связывание задач через `recording_id`.
- `0021` — удаление legacy `telegram_announcements.custom_emoji_id` вместе с сохранёнными значениями.
- `0022` — `game_metadata_twitchtracker`, перенос уже сохранённых TT-сводок и разделение исходных и вычисленных метрик.
- `0023` — `game_twitch_categories`, кроссворк Twitch category ID → игра.
- `0024` — ссылки на обзоры игр с метаданными.
- `0025` — заголовки ссылок на обзоры игр.
- `0026` — метаданные `stream_recordings`, Twitch VOD ID на клипах и устойчивые состояния/задачи синхронизации клипов.
- `0027` — медиатека и типизированные связи, перенос IGDB/Twitch превью, ссылки соцсетей; удаление legacy-колонок обложек.
- `0028` — уровни доступа, подробное описание и примеры команд;
- `0029…0032` — жанр общения, единые теги, краткое описание игры и хранение клипов;
- `0033…0035` — фильмы, их записи и оригинальные названия сериалов;
- `0036…0038` — присутствие пользователей в чате, VIP и награды 7TV.
- `0039` — захват задач Telegram.
- `0040` — решения редактора по тегам стримов.
- `0041` — резерв для сетевой подготовки импорта каталога.
- `0042` — индекс `ix_telegram_vods_latest` для выбора последней задачи панели Telegram по `stream_ended_at DESC NULLS LAST, id DESC`.
- `0043` — `event_videos` хранит идентификатор видео YouTube для каждого года итогов.
- `0044` — `lotto_rounds` и `lotto_tickets` хранят раунды, билеты, победителей и сроки VIP.
- `0045` — версия операции `vip_revision`, очередь по `vip_next_at`, счётчик ошибок чтения `vip_failures` и уникальный индекс на один незавершённый приз для Twitch ID. Остановить прежние обработчики перед обновлением. Прежние `pending` попадут на сверку, `active` сохранят исходный срок. При откате спорные операции остаются под ручным управлением.
- `0046` — частичный индекс `ix_lotto_winners` для истории победителей и проверки версий VIP.
- `0050` — [общий реестр VIP](#общий-реестр-vip) и перенос прав управления;
- `0051` — архив событий 7TV и состояние синхронизации;
- `0052` — переключения активного набора 7TV и запрос повторной сверки архива;
- `0053` — кеш оформления никнеймов и индекс по текущим логинам без учёта регистра.

Проверить текущую ревизию: `.venv\Scripts\python.exe -m alembic current`.

### Чтение лото

В каждом процессе API хранится один сериализованный публичный снимок.
Одновременные GET делят одну проверку версии в PostgreSQL. Версия и данные
читаются в одной транзакции REPEATABLE READ. Условный запрос при неизменной
версии не читает номера билетов. Отдельные по времени запросы проверяют
версию заново, включая изменения из бота и фоновых задач.

Версия учитывает раунд, время открытия, статус, количество ходов и билетов,
сумму ревизий призов победителей. Билеты и ходы только добавляются,
в раунде один победитель. При добавлении редактирования билетов или замены
выпавших чисел нужно расширить версию в `backend/repositories/lotto.py`.

### Восстановление VIP лото

Backend раз в минуту выбирает до 20 наступивших задач, начиная с самых старых.
Каждый переход сравнивает версию билета и увеличивает её. Во время запросов
VIP к Helix блокировка билета освобождена. Сбой чтения при истечении срока
откладывает проверку на 1, 2, 4 минуты и далее до часа.

После двух минут без ответа прерванная предварительная проверка `checking`
освобождает билет. Прерванные `pending` (выдача) и `removing` (снятие)
переходят в `review`. При неопределённом ответе запись сразу уходит на сверку.
Автоматического повтора спорной записи в Twitch нет. Смена канала также
останавливает снятие. Порядок действий ведущего описан в [инструкции](FRONTEND.md#сверка-vip-лото).

## Интеграционные тесты PostgreSQL

Для запуска нужны серверные утилиты PostgreSQL (`initdb`, `pg_ctl`, `postgres`)
и зависимости из `requirements.txt`. Docker и работающий сервер не требуются.
Укажите путь к установленной версии в текущей сессии PowerShell.

```powershell
$env:TEST_PG_BIN = 'C:\Program Files\PostgreSQL\18\bin'
.venv\Scripts\python.exe -m pytest tests/integration -q
# Права API и одновременный захват задач
.venv\Scripts\python.exe -m pytest tests/integration/test_api_permissions.py tests/integration/test_worker_claims.py -q
# Весь набор вместе с EventSub
.venv\Scripts\python.exe -m pytest tests -q
```

Без `TEST_PG_BIN` интеграционные тесты пропускаются. В CI используется PostgreSQL 16.
Фикстура запускает временный кластер на 127.0.0.1 со случайным портом и паролем.
Alembic получает отдельный `DATABASE_URL` в дочернем процессе. До импорта
приложения `tests/conftest.py` подставляет недоступный адрес БД на loopback.

Для проверки схемы без подключения к рабочей базе задайте `TEST_PG_BIN`
и запустите `.venv\Scripts\python.exe -m pytest tests/integration/test_migrations.py -q`.
Эти тесты входят в общий запуск CI. После `upgrade head` они вызывают
`alembic check` и отдельно сверяют первичные ключи и условия `CHECK`,
которые автогенерация может пропустить. Для сравнения PostgreSQL создаёт
таблицы из ORM в отдельной схеме внутри откатываемой транзакции.

При описании таблиц учитывайте три различия.

- `default` задаёт значение в SQLAlchemy, а `server_default` — в PostgreSQL.
  Если значение установлено на обоих уровнях, укажите оба параметра.
- Составной первичный ключ уже гарантирует уникальность своей комбинации
  колонок. Дополнительный `UniqueConstraint` на ту же комбинацию избыточен.
- Для уникального индекса из миграции используйте соответствующий
  `Index(..., unique=True)`. Параметр `Column(unique=True)` создаёт ограничение
  уникальности, которое Alembic отличает от самостоятельного индекса.

Фикстуры для проверки данных и параллельных запросов

- `pg_session` даёт одну сессию во внешней транзакции. В конце теста все
  изменения откатываются, включая вызовы репозиториев с `session.commit()`.
- `pg_sessions` создаёт для теста копию мигрированной БД во временном кластере.
  На время теста общая фабрика `AsyncSessionLocal` привязана к этой копии.
  Независимые сессии видят подтверждённые изменения друг друга. Так проверяются
  запросы к FastAPI через ASGI, отдельные сессии сервисов и блокировки очередей.
  Все сессии нужно закрыть до завершения теста, когда копия удаляется.

После прогона фикстура останавливает сервер и удаляет временный каталог.

Основная тестовая база создаётся через `alembic upgrade head` без начальных данных.
Отдельная база проверяет переход с `0006` на `0007`. Пересчёт часов в минуты
выполняется для всей статистики. Для слияния нужны обе игры из исторической
пары с ожидаемыми ID и названиями без учёта регистра. Неполные пары и чужие
игры с совпадающими ID сохраняются. Если база уже прошла `0007`, повторно
применять миграцию не нужно.
