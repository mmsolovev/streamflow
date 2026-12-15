# Самосбор статистики стримов: уход от TwitchTracker

Статус: реализовано (миграции `0017`–`0019`), изменения не закоммичены.
Дата: 2026-10-30.
Область: канал **Tabula** (`TWITCH_PRIMARY_CHANNEL`). Остальные каналы из
`TWITCH_CHANNELS` используются только для проверок команд и в статистику не
попадают.

## 1. Цель

Собирать статистику стримов самостоятельно, силами приложения, по ходу
трансляции, и обновлять `game_stats` из собственных данных. TwitchTracker
перестаёт быть обязательным звеном для новых стримов: он остаётся запасным
вариантом на случай проблем с runtime, источником исторического бэкфилла и
полей, которые нельзя восстановить (`avg_viewers`, `followers_per_hour`).

Требования, которые закрывает план:

1. Runtime-коллектор пишет сэмплы и агрегаты в PostgreSQL, а не в JSON-файлы.
2. Через 11 минут после конца стрима `game_stats` обновляется по runtime-данным.
3. История изменений с источником (`runtime` / `twitchtracker` / `manual`) и
   возможность отката.
4. История использования команд в БД.
5. Сообщения чата в БД + создание/обновление пользователей и их присутствия
   на стримах.
6. `avg_viewers` и `followers_per_hour` в `game_stats` обновляет только
   TwitchTracker.

## 2. Границы задачи

Входит:

- runtime → БД (сессии, сэмплы, 10-минутные бакеты);
- финализация стрима и отложенная агрегация `game_stats`;
- запись `streams`, `stream_titles`, `stream_games` из runtime;
- очередь отложенных задач и воркер;
- история изменений и откат;
- логи чата и команд, присутствие пользователей на стриме;
- бессрочное хранение чат-логов и точечное удаление по запросу;
- обновление технической документации.

Не входит (отдельные задачи):

- отказ от `streams.db` / legacy JSON целиком;
- админ-UI и HTTP API для статистики и откатов — откат только через CLI;
- пересборка Google Sheets-витрин;
- сбор статистики по чужим каналам. Все подписки `stream.online`,
  `stream.offline`, `channel.update`, `channel.follow.v2` и чат-лог ведутся
  только для `TWITCH_PRIMARY_CHANNEL` (Tabula). Остальные каналы из
  `TWITCH_CHANNELS` нужны только для проверок команд.

## 3. Как работает сейчас (as-is)

### 3.1 Runtime-коллектор

- `services/eventsub_service.py` создаёт `RuntimeStreamCollector` и подписки
  `stream.online` / `stream.offline` / `channel.update` / `channel.follow.v2`
  только для основного канала.
- `runtime/collector.py` держит активную сессию в памяти и сохраняет её в
  `storage/runtime/active_stream_session.json`; завершённые — в
  `completed_stream_sessions.json`.
- `runtime/sampler.py` раз в `STREAM_RUNTIME_SAMPLE_SECONDS` (60 с) тянет
  `fetch_streams` (viewers, title, category) и `channels/followers` (total).
- `runtime/metrics.py` считает avg/max viewers, hours watched, 10-минутные
  бакеты и `games_summary` по сегментам категорий.
- `add_finalize_listener(...)` — единственная точка подписки на конец сессии;
  сейчас слушателей, которые пишут в БД, нет.

### 3.2 Заготовки таблиц

`stream_runtime_samples` и `stream_runtime_buckets` есть в схеме, но не
заполняются. У обеих `stream_id` — FK на `streams.id` (int), а коллектор знает
только Twitch `stream_id` (text). Это главная причина, почему заготовки не
использовались.

### 3.3 TwitchTracker

- `parse_twitchtracker.py`: HTML → `streams` / `stream_titles` / `stream_games`,
  затем **аддитивный** `increment_game_stats_minutes` (прибавляет минуты).
- `load_game_stats.py::sync_game_stats` пишет из страницы игр **абсолютные**
  значения: `duration_minutes`, `avg_viewers`, `max_viewers`,
  `followers_per_hour`, `last_stream`.
- `update_streams_count` пересчитывает `streams_count` из `stream_games`.

Два разных способа записи `duration_minutes` (аддитивный и абсолютный) — уже
сейчас источник расхождений.

### 3.4 Команды и чат

- `core/bot.py::event_command_invoked` уже пишет `command_usage_logs` для
  успешных вызовов (`get_or_create_user` + `log_command_usage`).
- `event_message` — единственная точка, через которую проходят все сообщения
  чата; сейчас ничего не сохраняет.
- `chat_messages` объявлена, но не заполняется.
- `user_profiles.last_seen_at` обновляется только когда пользователь вызвал
  команду.

## 4. Проблемы и риски

### P1. Runtime знает Twitch stream_id, БД — `streams.id`

Нужен слой «найти/создать строку `streams` по `external_id`» в момент старта
сессии. Иначе FK-таблицы не заполнить. Дополнительно: `streams.external_id`
уникален, но nullable — TT-импорт может создать строку без него, и runtime
создаст вторую. Решение: единый резолвер `resolve_stream(external_id,
started_at)` с тем же допуском 30 минут, что и TT-импорт, и обязательная
запись `external_id` при создании.

### P2. Двойной учёт минут

Если runtime пишет `game_stats` инкрементально, а TT потом импортирует тот же
стрим, минуты задвоятся (и наоборот). Решение: **не инкрементировать вообще**.
`game_stats` пересчитывается из детализации:

```sql
duration_minutes = SUM(stream_games.duration_minutes)
streams_count    = COUNT(DISTINCT stream_games.stream_id)
last_stream      = MAX(streams.started_at)
max_viewers      = MAX(stream_games.peak_viewers)
```

Такой пересчёт идемпотентен: повторный запуск TT, повторная агрегация runtime,
частичный бэкфилл — всё даёт одно и то же. Аддитивный
`increment_game_stats_minutes` удаляется.

### P3. Провенанс `avg_viewers` / `followers_per_hour`

Их считает только TT, но в `game_stats` нет отметки, откуда значение. Нужны
`tt_synced_at` / `runtime_synced_at` и запись в историю изменений. Иначе нельзя
понять, почему у свежего стрима пустые средние.

### P4. Смена Twitch stream_id при реконнекте

Twitch при обрыве/перезапуске broadcast выдаёт новый `stream_id`. Сейчас
коллектор финализирует старую сессию и стартует новую — получаются два стрима
на один эфир. Решение: при `stream.online` с другим id в пределах окна
`STREAM_RECONNECT_WINDOW_SECONDS` (по умолчанию 11 минут) не создавать новый
`streams`, а пометить текущую сессию `superseded` и связать её с новой
(`superseded_by_session_id`), а агрегацию считать по обеим сессиям как по
одному стриму. Минимум — не терять сэмплы и корректно закрыть предыдущую.

### P5. Рестарт процесса и потеря данных

Сейчас активная сессия живёт в JSON; при падении процесса между сэмплами
теряется последний интервал, а `completed_stream_sessions.json` разрастается.
После перехода на БД каждая сессия — строка со `status`, и восстановление идёт
запросом `status IN ('collecting','finalized')`. JSON остаётся только как
одноразовый импорт старых данных.

### P6. Обрыв и «стрим короче 10 минут»

При обрыве `ended_at` может отсутствовать или быть раньше последнего сэмпла.
Нужны правила: `ended_at = max(last_sample_at, ended_at)`, минимум один сэмпл,
агрегация пропускается, если `duration < STREAM_MIN_AGGREGATE_SECONDS`
(например 60 с) — сессия помечается `skipped`, чтобы не портить статистику
нулями.

### P7. Отложенная задача и несколько процессов

`asyncio.sleep(660)` в памяти не выживает рестарт. Нужна таблица-очередь с
`check_at` и `SELECT ... FOR UPDATE SKIP LOCKED` (как `telegram/vod_jobs.py`,
там же дефолт 660 с). Воркер — в процессе бота (рядом с VOD-поллером), CLI —
для ручного «догнать».

### P8. Объём `chat_messages`

При 100 сообщениях/час и 4-часовом стриме — 400 строк/стрим, ~50k/год. Это
немного, но запись по одной на каждое сообщение добавляет latency в hot path и
риск «БД недоступна → бот встал». Решение: буфер в памяти + пакетная вставка
(`flush` каждые N сообщений или T секунд), `ON CONFLICT (twitch_message_id) DO
NOTHING`, отдельная задача, ошибки логируются и не ломают чат.

### P9. Дубли EventSub

`channel.chat.message` может прийти повторно (reconnect, shared chat). Нужен
`twitch_message_id` с UNIQUE — иначе двойной счёт сообщений и присутствия.

### P10. Приватность

По решению владельца хранение сообщений чата **не отражается в Политике
конфиденциальности**, текст `frontend/src/pages/PrivacyPage.tsx` не меняется.
Технически остаются: ограничение доступа к БД и бэкапам, `deleted_at` для
точечного удаления и `CHAT_LOG_RETENTION_DAYS` для возможной чистки. Если
требования площадки или законодательства изменятся, вопрос пересматривается
отдельной задачей.

### P11. Таймзоны и типы

Даты в БД — naive UTC. TT-бакеты считаются в фиксированном MSK. Runtime должен
писать naive UTC и строить бакеты по UTC-границам, а не по MSK, иначе границы
не совпадут при сверке. В истории изменений значения хранить текстом (чтобы
поддержать int/float/datetime/null без потерь).

### P12. Производительность расчётов

`recalculate_all_metrics` пересчитывает всё по всем сэмплам на каждом тике —
O(n²) за стрим. После перехода на БД: сэмпл пишется строкой, бакет
обновляется инкрементально (`viewers_sum`, `sample_count`, `max_viewers`), а
полный пересчёт нужен только на финализации.

### P13. Частичные/недоступные данные

- `channels/followers` требует scope `moderator:read:followers`; при отказе
  коллектор выключает сбор фолловеров до рестарта (сейчас так и есть). Нужно
  писать `NULL`, а не 0, и не считать это ошибкой стрима.
- `channel.follow.v2` может не приходить (нет scope/подписки) — тогда
  `followers_per_hour` из runtime недостоверен. Поэтому по решению владельца
  это поле остаётся за TT.
- Категория «Just Chatting» попадает в `games` как обычная игра (так же, как в
  TT). Это осознанно: витрина и сейчас так работает.

### P14. Конкурентные записи и откат

TT-импорт может применить батч, пока runtime-агрегатор пишет свой. Нужны:
короткие транзакции, блокировка строк `game_stats` (`SELECT ... FOR UPDATE` по
game_id в стабильном порядке — защита от дедлока), и правило отката
«откатываю только если текущее значение равно записанному»; иначе частичный
откат с отчётом.

### P15. Кто владеет планировщиком

Воркер агрегации должен работать в одном процессе. Кандидат — бот (там уже
есть EventSub, Telegram-поллер и доступ к БД). Backend и CLI не должны
запускать агрегацию автоматически, иначе гонки. Фича-флаг
`STREAM_STATS_WORKER_ENABLED`.

## 5. Целевая модель данных

Три миграции (`0017`–`0019`), применяемые поверх `0016`.

### 5.1 `0017_runtime_self_collection.py`

**`stream_runtime_sessions` (новая)** — замена JSON-сессиям.

| Поле | Тип | Заметка |
|---|---|---|
| `id` | bigserial PK | |
| `stream_id` | int FK `streams.id` | UNIQUE, NOT NULL |
| `twitch_stream_id` | text | NOT NULL, индекс |
| `broadcaster_id` | bigint | |
| `status` | varchar(20) | collecting/finalized/aggregating/aggregated/failed/cancelled/skipped |
| `started_at` | datetime | NOT NULL |
| `ended_at` | datetime | |
| `finalized_at` | datetime | |
| `finalize_reason` | text | eventsub.stream_offline / superseded / recovered_* |
| `last_sample_at` | datetime | |
| `samples_count` | int | default 0 |
| `superseded_by_session_id` | bigint FK self | реконнект |
| `collector_version` | int | default 3 |
| `created_at`, `updated_at` | datetime | |

Индексы: `(status)`, `(twitch_stream_id)`, `(status, started_at)`.

**`stream_runtime_samples` (alter)**

- `stream_session_id` bigint FK `stream_runtime_sessions.id` (nullable, для
  старых строк);
- `category_id` text;
- `viewers_source` varchar(30) (sampling.loop / bootstrap / stream.online /
  stream.finalize);
- UNIQUE `(stream_id, sampled_at)` — идемпотентная вставка.

**`stream_runtime_buckets` (alter)**

- `stream_session_id` bigint FK;
- `duration_hours` numeric(6,4);
- `hours_watched` numeric(10,2);
- `viewers_sum` bigint, `sample_count` int — для инкрементального upsert;
- UNIQUE `(stream_id, bucket_start)`.

**`stream_stats_jobs` (новая)** — очередь отложенной агрегации.

| Поле | Тип |
|---|---|
| `id` | bigserial PK |
| `stream_session_id` | bigint FK UNIQUE |
| `stream_id` | int FK |
| `check_at` | datetime NOT NULL (индекс) |
| `status` | varchar(20) pending/processing/done/failed/cancelled |
| `attempts` | int default 0 |
| `last_error` | text |
| `locked_at`, `locked_by` | datetime / text |
| `created_at`, `updated_at` | datetime |

Индекс `(status, check_at)`.

**`game_stats` (alter)**

- `tt_synced_at` datetime, `runtime_synced_at` datetime;
- `last_change_batch_id` bigint FK `stats_change_batches.id` добавляется в
  `0018` (таблица появляется там же);
- `synced_at` остаётся NOT NULL, обновляется при любой записи.

**`games` (alter)**

- `twitch_category_id` text, индекс. Нужен, чтобы категория, переименованная в
  Twitch, не создавала новую игру. Резолвер: по id → по имени → по алиасу.

### 5.2 `0018_stats_history.py`

**`stats_change_batches`** — один батч = один прогон (TT-страница,
runtime-агрегация, ручная правка, откат).

| Поле | Тип |
|---|---|
| `id` | bigserial PK |
| `source` | varchar(20): `runtime` / `twitchtracker` / `manual` / `rollback` |
| `action` | varchar(20): `apply` / `rollback` |
| `reason` | text |
| `stream_id` | int FK nullable |
| `stream_session_id` | bigint nullable |
| `status` | varchar(20): applied/partially_reverted/reverted |
| `changes_count` | int |
| `reverted_by_batch_id` | bigint FK self nullable |
| `created_at`, `applied_at` | datetime |
| `meta` | jsonb (страница TT, версия коллектора, commit) |

**`stats_change_log`** — построчные изменения.

| Поле | Тип |
|---|---|
| `id` | bigserial PK |
| `batch_id` | bigint FK, индекс |
| `entity` | varchar(30): game_stats/stream/stream_game |
| `entity_id` | bigint |
| `field` | varchar(40) |
| `old_value` | text |
| `new_value` | text |
| `changed_at` | datetime |

Индекс `(entity, entity_id, changed_at DESC)` — «история игры».

### 5.3 `0019_chat_and_command_logs.py`

**`chat_messages` (alter)**

- `twitch_message_id` text UNIQUE (nullable для legacy);
- `stream_id` int FK `streams.id` nullable;
- `channel_login` text — всегда основной канал (Tabula); колонка оставлена для
  диагностики и будущих изменений;
- `is_command` boolean default false;
- `reply_parent_message_id` text;
- `deleted_at` datetime (chat clear / удаление по запросу);
- индексы `(stream_id, created_at)`, `(user_id, created_at)`.

**`stream_chat_participants` (новая)** — присутствие на стриме.

| Поле | Тип |
|---|---|
| `id` | bigserial PK |
| `stream_id` | int FK |
| `user_id` | int FK `users.id` |
| `first_message_at`, `last_message_at` | datetime |
| `messages_count` | int default 0 |

UNIQUE `(stream_id, user_id)`, индекс `(user_id, last_message_at DESC)`.

**`command_usage_logs` (alter)**

- `stream_id` int FK nullable;
- `invoked_name` text (алиас, которым вызвали);
- `twitch_message_id` text, индекс — связь с `chat_messages`;
- **логируются только успешные вызовы** (как сейчас): отдельного `status` нет,
  ошибки, кулдауны и отказы по правам не пишутся;
- `command_id` остаётся NOT NULL (неизвестные команды не логируем).

## 6. Целевые потоки

```
stream.online ──► resolve_stream(external_id) ──► stream_runtime_sessions(collecting)
                                     │
sampling loop (60s) ─────────────────┼──► stream_runtime_samples (insert)
                                     └──► stream_runtime_buckets (upsert 10m)
channel.update ──► stream_titles (insert) + game_segments (в памяти/сессии)
stream.offline ──► finalize: ended_at, streams, stream_games, session=finalized
                                     │
                                     └──► stream_stats_jobs(check_at = ended_at + 11m)
                                            │
worker (bot process, poll 30s) ─────────────┘
   └──► recompute game_stats по затронутым играм
        └──► stats_change_batches + stats_change_log
```

### 6.1 Старт стрима

1. `resolve_stream(twitch_stream_id, started_at, title)`:
   - искать `streams.external_id == twitch_stream_id`;
   - иначе искать по `started_at` ± 30 мин (как TT);
   - иначе создать `Stream(external_id=..., started_at, title, created_at)`.
2. Создать/переоткрыть `stream_runtime_sessions` (`status='collecting'`,
   `collector_version=3`).
3. Если для `stream_id` есть `pending`-задача агрегации с `check_at` в будущем
   (тот же Twitch id снова live) — `status='cancelled'`, сессия переоткрывается.
4. Первый сэмпл (`reason='stream.online'`) — чтобы стрим не остался без данных.

### 6.2 Сэмплирование

- Вставка `stream_runtime_samples` (naive UTC, `ON CONFLICT DO NOTHING`).
- Upsert бакета: `viewers_sum += viewers`, `sample_count += 1`,
  `max_viewers = max(...)`, `avg_viewers = viewers_sum / sample_count`,
  `followers_gained` — разница первого и последнего `followers` в бакете.
- Обновление `stream_runtime_sessions.last_sample_at`, `samples_count`.
- В памяти остаётся только «живой» срез для чат-команд (`!время` и т.п.);
  источник истины для агрегации — БД.
- Сессия фиксируется в БД на каждом сэмпле (не только на финализации), чтобы
  рестарт не терял окно.

### 6.3 Смена категории и названия

- `channel.update` → вставка `stream_titles` (`started_at`, `is_initial=false`)
  и закрытие/открытие `game_segments` в сессии.
- Сегменты в БД не дублируем отдельной таблицей: на финализации они
  превращаются в `stream_games` с `position` по порядку начала. Это совпадает
  с позициями TT, поэтому повторный TT-импорт обновит те же строки.

### 6.4 Финализация

1. `ended_at = max(ended_at из stream.offline, last_sample_at)`;
2. дописать финальный сэмпл (viewers/followers, если стрим ещё live);
3. обновить `streams`: `ended_at`, `duration_minutes`, `avg_viewers`,
   `max_viewers`, `followers_gained`, `title`;
4. `stream_titles` — дозаписать историю;
5. `stream_games` — upsert по `(stream_id, position)`, `duration_minutes`
   клампится в `[started_at, ended_at]`, `avg_viewers`/`peak_viewers` — по
   сэмплам сегмента, `followers_gained` — по follow-событиям;
6. `session.status='finalized'`, `finalized_at=now`;
7. enqueue `stream_stats_jobs(check_at = ended_at + 660)`;
8. уведомить `finalize_listeners` (Telegram, Sheets — существующие
   потребители, если появятся).

`duration < STREAM_MIN_AGGREGATE_SECONDS` → `status='skipped'`, задача не
создаётся.

### 6.5 Агрегация `game_stats` (идемпотентная)

```python
async def recompute_game_stats(session, game_ids, *, batch_id=None):
    # 1) агрегаты из детализации
    # 2) сравнение с текущими значениями
    # 3) запись только изменившихся полей + лог в stats_change_log
```

- `duration_minutes`, `streams_count`, `last_stream`, `max_viewers` — из
  `stream_games` / `streams`.
- `avg_viewers`, `followers_per_hour` — **не трогаем** (владелец — TT).
- `runtime_synced_at = now()`.
- Один батч `source='runtime'`, `stream_id`, `stream_session_id`.
- Строки `game_stats` блокируются `SELECT ... FOR UPDATE` в порядке `game_id`.

После TT-импорта вызывается тот же `recompute_game_stats` для затронутых игр,
плюс TT пишет `avg_viewers`/`followers_per_hour`/`tt_synced_at` и свой батч
`source='twitchtracker'`. Аддитивный инкремент удаляется.

### 6.6 Реконнект, краш, рестарт

- `stream.online` с новым Twitch id в пределах 11 минут от `ended_at`:
  - старая сессия `status='superseded'`, `superseded_by_session_id = новая`;
  - задача старой сессии `cancelled`;
  - новая сессия привязывается к **тому же** `streams.id`;
  - агрегация считается по объединению сессий.
- Bootstrap бота: `status IN ('collecting')` + live stream.
  - id совпал — продолжить;
  - id другой — финализировать старую с `ended_at = last_sample_at`,
    `reason='recovered_new_live_stream'`, стартовать новую;
  - live нет — финализировать (`reason='recovered_offline'`).
- Если воркер не успел обработать задачу (процесс был выключен) — она
  подхватится при следующем старте, `check_at` уже в прошлом.

### 6.7 Чат

- Логируется **только основной канал (Tabula)**. Для остальных каналов из
  `TWITCH_CHANNELS` сообщения не сохраняются: они нужны только для проверок
  команд.
- `core/bot.py::event_message`: после фильтров (эхо, `source_broadcaster`,
  `BOT_ENABLED`) — поставить сообщение в очередь `services/chat_log_service.py`.
- Воркер батча: `INSERT ... ON CONFLICT (twitch_message_id) DO NOTHING`,
  `users`/`user_profiles` — bulk `get_or_create` (существующий
  `user_service.py`, но пакетно, без HTTP-обогащения на каждое сообщение),
  upsert `stream_chat_participants`.
- Обновление `user_profiles.last_seen_at` при сообщении (не только при
  команде) — это и есть «когда последний раз был на стриме». Плюс
  `stream_chat_participants.last_message_at` — «на каком стриме».
- Команды (`!...`) пишутся и в чат, и в `command_usage_logs`; связь —
  `twitch_message_id`.
- Хранение: **бессрочное** (решение владельца). `deleted_at` — для точечного
  удаления по запросу; опциональная ночная задача чистки включается через
  `CHAT_LOG_RETENTION_DAYS>0` (0 = хранить бессрочно).
- Следствие для объёма: ~50k строк/год при 100 сообщениях/час. Это немного,
  но при росте нагрузки стоит заранее заложить месячное партиционирование
  `chat_messages` по `created_at` (отдельная миграция, не в этой задаче).

### 6.8 Команды

- Расширить `log_command_usage`: `stream_id`, `invoked_name`,
  `twitch_message_id`.
- Логируются **только успешные** вызовы, как сейчас. `event_command_error`,
  кулдауны и отказы по правам не пишутся.
- Для каналов, отличных от основного, успешные команды логируются с их
  `streamer_id` (они и сейчас так работают), но чат и статистика по ним не
  собираются.
- Запись — через ту же очередь, что и чат, чтобы не блокировать ответ.

### 6.9 История и откат

- Любая запись в `game_stats` / `streams` / `stream_games` идёт через
  `services/stats_history.py::apply_changes(batch, changes)`.
- `changes` = `[(entity, entity_id, field, old, new)]`; пишутся только реально
  изменившиеся поля.
- Откат — только CLI:
  `python -m pipeline.orchestrator.rollback_stats --batch <id>` (или
  `--stream <id>`):
  1. читает `stats_change_log` батча в обратном порядке;
  2. для каждой записи проверяет `текущее == new_value`; если нет — пропускает
     и помечает;
  3. пишет `old_value`, создаёт новый батч `action='rollback'`,
     `reverted_by_batch_id`;
  4. старый батч → `reverted` / `partially_reverted`.
- Откат не «перетирает» более поздние правки: расхождения попадают в отчёт.
- HTTP API и админ-UI не делаем.

## 7. Сосуществование с TwitchTracker

| Поле `game_stats` | Runtime | TwitchTracker |
|---|---|---|
| `duration_minutes` | пересчёт из `stream_games` | пересчёт из `stream_games` (те же строки) |
| `streams_count` | пересчёт | пересчёт |
| `last_stream` | пересчёт | пересчёт |
| `max_viewers` | пересчёт из `stream_games.peak_viewers` | пересчёт |
| `avg_viewers` | не пишет | пишет |
| `followers_per_hour` | не пишет | пишет |

Правила:

1. TT-импорт остаётся включённым: запасной вариант при проблемах runtime,
   исторический бэкфилл и единственный источник `avg_viewers` /
   `followers_per_hour` для любых стримов.
2. `parse_twitchtracker.py` больше не вызывает `increment_game_stats_minutes`,
   а вызывает `recompute_game_stats(affected_games)`.
3. `sync_game_stats` пишет **только** `avg_viewers` и `followers_per_hour`
   (+ `tt_synced_at`) и создаёт батч `twitchtracker`. `duration_minutes`,
   `max_viewers`, `last_stream`, `streams_count` из TT-страницы игр больше не
   пишутся: их источник — детализация `stream_games` / `streams`. Значения TT,
   отличающиеся от пересчитанных, попадают только в историю изменений.
4. Флаг `TWITCHTRACKER_IMPORT_ENABLED=true` по умолчанию: импорт можно
   отключить без удаления кода, но ломать его нельзя — при сбое агрегации
   TT-импорт остаётся страховкой.
5. В UI `avg_viewers`/`followers_per_hour` у стримов без TT показываются как
   «—», а не `0` и не пустая ячейка. После импорта TT значение подтянется
   само (источник — `tt_synced_at`).
6. Runtime-агрегация не должна блокировать TT: если задача упала, стрим
   остаётся `failed`, его можно пересчитать CLI или дождаться TT-импорта.

## 8. Конфигурация

Новые переменные (`.env.example`, `config/settings.py`):

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `STREAM_RUNTIME_SAMPLE_SECONDS` | 60 | интервал сэмплов (есть) |
| `STREAM_STATS_AGGREGATION_DELAY_SECONDS` | 660 | задержка перед агрегацией (11 мин) |
| `STREAM_STATS_WORKER_INTERVAL_SECONDS` | 30 | период воркера |
| `STREAM_STATS_WORKER_ENABLED` | true | воркер в процессе бота |
| `STREAM_RECONNECT_WINDOW_SECONDS` | 660 | окно склейки реконнекта |
| `STREAM_MIN_AGGREGATE_SECONDS` | 60 | минимальная длительность |
| `CHAT_LOG_ENABLED` | true | запись чата основного канала |
| `CHAT_LOG_RETENTION_DAYS` | 0 | 0 = хранить бессрочно |
| `CHAT_LOG_BATCH_SIZE` / `CHAT_LOG_FLUSH_SECONDS` | 50 / 5 | батчи |
| `TWITCHTRACKER_IMPORT_ENABLED` | true | TT-импорт |

Статистика и чат всегда привязаны к `TWITCH_PRIMARY_CHANNEL` (Tabula);
отдельная переменная для этого не вводится, чтобы не было второго источника
истины.

## 9. Этапы работ

### Этап 0. Подготовка (0.5 дня)

- Фича-флаги и константы в `config/settings.py`, `.env.example`.
- Зафиксировать текущие значения `game_stats` для сверки (снимок перед
  изменениями).

### Этап 1. Схема БД (1–1.5 дня)

- Миграции `0017`–`0019`, модели в `database/models.py`.
- Проверка `alembic revision --autogenerate` (пустой diff).
- Индексы и уникальные ключи, обратная совместимость (все новые колонки
  nullable).

### Этап 2. Runtime → БД (2–3 дня)

- `runtime/repository.py`: `resolve_stream`, `claim_or_create_session`,
  `reopen_session`, `insert_sample`, `upsert_bucket`, `finalize_session`,
  `load_collecting_sessions`.
- `runtime/collector.py`: убрать `storage.*` из hot path, писать в БД;
  восстановление из БД.
- `runtime/metrics.py`: инкрементальный бакет + финальный пересчёт.
- Одноразовый импорт `storage/runtime/completed_stream_sessions.json` и
  `active_stream_session.json` в БД (`pipeline/orchestrator/import_runtime_json.py`).
- Вывод `runtime/storage.py` из рабочего пути (файл можно оставить
  неиспользуемым до этапа 6).

**Приёмка:** после рестарта бота активная сессия восстанавливается, сэмплы
продолжают писаться, дублей нет.

### Этап 3. Финализация и агрегация (2–3 дня)

- `services/stats_aggregation_service.py`: `recompute_game_stats`,
  `apply_stream_finalization`.
- `runtime/aggregation_jobs.py`: enqueue/claim/process (по образцу
  `telegram/vod_jobs.py`).
- Воркер в `core/bot.py` (рядом с Telegram-сервисом) или в
  `services/deferred_service.py`.
- CLI `python -m pipeline.orchestrator.aggregate_streams --due|--stream N|--all`.
- Замена `increment_game_stats_minutes` на пересчёт в TT-пайплайне.

**Приёмка:** стрим → через 11 минут `game_stats` обновлён; повторный запуск
даёт те же числа; TT-импорт не задваивает минуты.

### Этап 4. История и откат (1.5–2 дня)

- `services/stats_history.py` (`apply_changes`, `record_batch`).
- Перевод `sync_game_stats`, runtime-агрегации и `upsert_stream_from_page` на
  батчи.
- `pipeline/orchestrator/rollback_stats.py`.

**Приёмка:** откат батча возвращает прошлые числа, более поздние правки не
теряются, есть отчёт о пропусках.

### Этап 5. Чат и команды (2 дня)

- `services/chat_log_service.py` (очередь, батч, дедуп, участники; только
  основной канал).
- Хук в `core/bot.py::event_message`; расширение `event_command_invoked` и
  `command_usage_service` (только успешные вызовы).
- Политика конфиденциальности не меняется (решение владельца).

**Приёмка:** сообщение появляется в БД ≤ 5 с, повтор не дублируется, у
пользователя обновляется `last_seen_at`, есть запись в
`stream_chat_participants`; сообщения из других каналов не сохраняются.

### Этап 6. Документация и уборка (0.5–1 день)

- `docs/DATABASE.md`, `docs/ARCHITECTURE.md`, `docs/DATA_SOURCES.md`,
  `docs/CHAT_COMMANDS.md` (если меняются логи команд).
- Удаление неиспользуемого JSON-хранилища и старых функций.
- Метрики/логи: счётчики сэмплов, провалов агрегации, длины очереди.

Итого: ~9–13 рабочих дней.

## 10. Тесты

Unit (без БД, в стиле существующих `tests/`):

- `test_runtime_bucket_math.py`: границы 10-минутных бакетов, клампинг
  сегментов, стрим < 10 минут, отсутствие сэмплов, avg/max.
- `test_runtime_finalize.py`: `ended_at` из последнего сэмпла, длительность,
  пропуск коротких стримов, формирование `stream_games`.
- `test_stats_jobs.py`: `check_at = ended_at + 660`, отмена при
  переоткрытии, backoff при ошибке.
- `test_stats_history.py`: сравнение `old`/`new`, guard отката
  («текущее != new → пропуск»), формат значений.
- `test_chat_log.py`: дедуп по `twitch_message_id`, фильтр эха, ключ
  присутствия, поведение при `CHAT_LOG_RETENTION_DAYS=0` (ничего не удаляется).

Интеграционные (опционально, при `DATABASE_URL` и `docker compose up db`):

- Полный цикл: online → 3 сэмпла → offline → job → `game_stats` совпадает с
  ручным расчётом.
- Повторная агрегация идемпотентна.
- TT-импорт после runtime не меняет `duration_minutes`.
- Откат батча.

Ручной чек-лист: рестарт бота в середине стрима, обрыв на 2 минуты,
переименование категории, стрим без фолловеров, недоступная БД.

## 11. Операционка

- `python -m runtime.cli status` — активные сессии, очередь, последние батчи.
- `python -m pipeline.orchestrator.aggregate_streams --all --since 2026-10-01`
  — догон.
- `python -m pipeline.orchestrator.rollback_stats --batch N` — откат.
- Бэкап: `pg_dump` перед первым включением автоагрегации.
- Наблюдаемость: WARNING при `samples_count == 0`, при `failed` задаче, при
  расхождении `SUM(stream_games.duration_minutes)` и `game_stats` (сверка раз
  в сутки).

## 12. Принятые решения

1. **Откат — только CLI** (`pipeline/orchestrator/rollback_stats.py`).
   HTTP API и админ-UI не делаем; при необходимости добавляются позже без
   изменения схемы.
2. **Чат хранится бессрочно**, полный текст. `deleted_at` — для точечного
   удаления по запросу. `CHAT_LOG_RETENTION_DAYS=0` по умолчанию. В Политике
   конфиденциальности хранение сообщений **не отражается** (решение владельца).
3. **TwitchTracker остаётся включённым** — запасной вариант и единственный
   источник `avg_viewers` / `followers_per_hour` / исторического бэкфилла.
4. **В UI у стримов без TT — «—»** для `avg_viewers` / `followers_per_hour`.
5. `streams` / `stream_games` / `stream_titles` пишутся из runtime (без этого
   нет детализации для идемпотентного пересчёта).
6. **Из TT не пишутся** `duration_minutes`, `max_viewers`, `last_stream`,
   `streams_count`: они всегда пересчитываются из `stream_games` / `streams`.
   Значения TT, отличающиеся от пересчитанных, сохраняются только в истории
   изменений.
7. **Статистика и чат — только для канала Tabula**
   (`TWITCH_PRIMARY_CHANNEL`). Остальные каналы из `TWITCH_CHANNELS`
   используются только для проверок команд.
8. **Логируются только успешные вызовы команд.** Ошибки, кулдауны и отказы по
   правам в `command_usage_logs` не пишутся.
9. Сообщения самого бота не дублируются в чат-логе: используется существующий
   фильтр эха в `event_message`; сообщения стримера и других пользователей
   сохраняются.

## 13. Затрагиваемые файлы

Новые:

- `alembic/versions/0017_runtime_self_collection.py`
- `alembic/versions/0018_stats_history.py`
- `alembic/versions/0019_chat_and_command_logs.py`
- `runtime/repository.py`
- `runtime/aggregation_jobs.py`
- `services/stats_aggregation_service.py`
- `services/stats_history.py`
- `services/chat_log_service.py`
- `pipeline/orchestrator/aggregate_streams.py`
- `pipeline/orchestrator/rollback_stats.py`
- `pipeline/orchestrator/import_runtime_json.py`
- `tests/test_runtime_bucket_math.py`, `test_runtime_finalize.py`,
  `test_stats_jobs.py`, `test_stats_history.py`, `test_chat_log.py`

Изменяемые:

- `database/models.py`
- `runtime/collector.py`, `runtime/metrics.py`, `runtime/session.py`
- `runtime/storage.py` (вывод из эксплуатации)
- `services/eventsub_service.py` (передача broadcaster/stream в коллектор)
- `core/bot.py` (чат-хук, воркер, расширенное логирование команд)
- `services/command_usage_service.py`, `services/user_service.py` (bulk)
- `pipeline/load/load_stream_page.py` (удаление аддитивного инкремента)
- `pipeline/load/load_game_stats.py` (провенанс, батчи)
- `pipeline/orchestrator/parse_twitchtracker.py`
- `config/settings.py`, `.env.example`
- `docs/DATABASE.md`, `docs/ARCHITECTURE.md`, `docs/DATA_SOURCES.md`
- `README.md` (раздел runtime)
