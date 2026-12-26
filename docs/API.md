# HTTP API

`FastAPI`-приложение в `backend/`, точка входа `backend.main:app`.

- База: `/api/v1` (`BACKEND_API_PREFIX`, по умолчанию `/api/v1`).
- Swagger UI: `/docs`, OpenAPI: `/openapi.json`, ReDoc: `/redoc`.
- Локальный запуск:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

## Авторизация

Twitch OAuth + серверные cookie-сессии. Токены на фронтенде не хранятся.

| Cookie | HttpOnly | Назначение |
|---|---|---|
| `backend_session_id` | да | id web-сессии |
| `backend_csrf_token` | нет | CSRF-токен (double-submit) |
| `backend_oauth_state` | да | одноразовый OAuth `state` |

- `GET /auth/login` → `307` на Twitch. Если OAuth не настроен — `503`.
- `GET /auth/callback` проверяет `state`, создаёт сессию и делает `303` на
  `BACKEND_FRONTEND_URL?login=success`, если URL задан; иначе JSON `UserView`.
- `GET /auth/me` → `UserView` или `401`.
- `POST /auth/logout` → `204`.
- `GET /auth/streamer/status` — статус расширенного стримерского токена.

`UserView`: `id`, `login`, `display_name`, `role`, `capabilities`,
`is_streamer`, `is_admin`, `restrictions` (точный набор полей — в
`backend/schemas/auth.py`).

Для `POST` / `PATCH` / `PUT` / `DELETE` нужен заголовок:

```
X-CSRF-Token: <cookie backend_csrf_token>
```

Cookie `SameSite=Lax`, `BACKEND_COOKIE_SECURE=true` на production HTTPS.
CORS задаётся `BACKEND_CORS_ORIGINS` (конкретные origin, credentials включены).

## Форматы

Списки — `Page`:

```json
{"items": [], "total": 0, "total_all": 0, "aggregates": {}, "limit": 100, "offset": 0}
```

`limit` — 1..500 (по умолчанию 100), `offset` >= 0. Некоторые списки
дополнительно отдают `total_all` и `aggregates`.

Ошибки — единый конверт:

```json
{"detail": {"code": "not_found", "message": "Игра не найдена."}}
```

Коды: `unauthorized` (401), `forbidden` (403), `csrf_failed` (403),
`not_found` (404), `validation_error` (422), `oauth_not_configured` (503),
`error` (прочие HTTP-ошибки).

Даты/время — ISO 8601 naive UTC (`2026-01-07T18:30:00`). Локальное время —
на фронтенде. `hours`/`duration_hours` — часы с одним знаком после запятой,
`duration_minutes` — целые минуты.

## Публичные эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health` | `{status, database}` |
| GET | `/games` | список игр |
| GET | `/games/current-stream` | игры текущего стрима и сессий, ожидающих агрегации |
| GET | `/games/covers` | обложки |
| GET | `/games/filters` | фильтры игр |
| GET | `/games/search?q=` | поиск игры |
| GET | `/games/{game_id}` | детали игры |
| GET | `/games/{game_id}/streams` | стримы с игрой |
| GET | `/streams` | список стримов (`date`, `from`, `to`, `stream_id`, фильтры) |
| GET | `/streams/filters` | фильтры стримов |
| GET | `/streams/current` | текущая runtime-сессия (если сэмпл не старше 3 минут) |
| GET | `/streams/{stream_id}` | один стрим |
| GET | `/streams/{stream_id}/tags` | полные имена тегов и решения редактора |
| GET | `/media/recordings` | пагинированный каталог доступных Twitch VOD; фильтр `game:<id>` |
| GET | `/media/clips` | пагинированный каталог клипов; `period=day|week|month|all`, сортировка по просмотрам по умолчанию; фильтры `game:<id>`, `creator:<id>`, `stream:<id>` |
| GET | `/media/filters?section=recordings|clips` | фильтры игр, авторов клипов и стримов |
| GET | `/media/social-links` | активные ссылки для меню канала |
| GET | `/media/assets/{asset_id}/content` | публичный контент файла медиатеки |
| GET | `/releases` | ожидаемые релизы |
| GET | `/releases/filters` | фильтры релизов |
| GET | `/recommendations` | рекомендации |
| GET | `/recommendations/filters` | фильтры рекомендаций |
| GET | `/recommendations/search?query=Celeste` | поиск игры для рекомендации, параметр `query` обязателен. При перегрузке возвращает 429 `igdb_busy` с `Retry-After`, при сбое IGDB — 503 `igdb_unavailable` |
| GET | `/hltb` | игры с HLTB-данными |
| GET | `/bot-commands` | публичные команды и команды, разрешённые текущей роли |
| GET | `/bot-commands/{command_name}` | подробности, примеры, aliases и статистика; скрытая команда возвращает 404 |
| GET | `/meta/channel` | информация о канале |
| GET | `/meta/genres`, `/meta/platforms` | справочники |
| GET | `/users/search?q=` | поиск пользователей |
| GET | `/auth/login`, `/auth/callback`, `/auth/me` | OAuth |
| GET | `/vip/status` | статус механики VIP (только администратор) |
| GET | `/7tv/status` | статус механики 7TV (только администратор) |

### Нагрузка каталога игр

Список `GET /games` получает страницу, глобальные ранги и счётчики одним
SQL-запросом. `total` учитывает фильтры. `total_all`, `liked` и `completed`
относятся ко всему каталогу, даже при пустой странице. При равенстве ключа
сортировки учитываются название и ID. Жанры внутри строки отсортированы по
названию. Последний эфир, обложка и теги выбираются для видимых игр.

Одновременные одинаковые запросы списка или одной карточки используют
результат одного выполняющегося чтения в процессе API. После его завершения
данные заново читаются из БД. `BACKEND_CATALOG_READ_LIMIT` ограничивает
число таких чтений (по умолчанию 3), остальные ожидают свободного места.
Лимит не распространяется на фоновые задания, авторизацию и другие маршруты.

## Запись (нужна сессия + CSRF)

| Метод | Путь | Доступ | Тело |
|---|---|---|---|
| PATCH | `/games/{game_id}/streamer-state` | `EDIT_TABLES` | `{liked: bool, completed: bool}` |
| PATCH | `/games/{game_id}/reviews` | `EDIT_TABLES` | `{links: [{title, url}]}` (подпись и HTTPS-ссылка) |
| POST | `/games/{game_id}/refresh-igdb` | `EDIT_TABLES` | ровно одно из `{igdb_id}` / `{igdb_url}` |
| POST | `/games/{game_id}/refresh-hltb` | `EDIT_TABLES` | — |
| PATCH | `/games/{game_id}/tags` | `EDIT_TABLES` | `{genres: string[], platforms: string[]}` |
| PUT | `/games/{game_id}/cover/url` | `EDIT_TABLES` | `{url}` |
| POST | `/games/{game_id}/cover/file` | `EDIT_TABLES` | multipart `file` |
| DELETE | `/games/{game_id}/cover` | `EDIT_TABLES` | удалить ручную обложку |
| PATCH | `/games/{game_id}/igdb-id` | `EDIT_TABLES` | `{igdb_id: str|null}`; `null` удаляет только IGDB-метаданные |
| PATCH | `/releases/{game_id}/interested` | `EDIT_TABLES` | `{interested: bool}` |
| POST | `/streams/{stream_id}/participants` | streamer/admin | `{user_login: str}` |
| PATCH | `/streams/{stream_id}/tags` | `EDIT_TABLES` | `{tags: string[], expected_tags?: string[], reset_tags?: string[]}` |
| DELETE | `/streams/{stream_id}/participants/{user_id}` | streamer/admin | — |
| PUT | `/media/recordings/{recording_id}/preview/url` | `EDIT_TABLES` | `{url}` |
| POST | `/media/recordings/{recording_id}/preview/file` | `EDIT_TABLES` | multipart `file` |
| DELETE | `/media/recordings/{recording_id}/preview` | `EDIT_TABLES` | удалить ручное превью |
| POST | `/recommendations` | `RECOMMEND` | `{query: str}` |
| DELETE | `/recommendations/{game_id}` | `RECOMMEND` | — |
| POST | `/hltb/lookup` | `EDIT_TABLES` | `{url: str}` |
| POST | `/hltb` | `EDIT_TABLES` | `{url: str, game_id?: int}` |
| POST | `/bot-commands` | `ADMIN_COMMANDS` | `{name, description, bot_name?, access_level?, details?, examples?}` |
| PATCH | `/bot-commands/{command_id}` | `ADMIN_COMMANDS` | `{is_visible?: bool, is_active?: bool}` |
| PATCH | `/vip/status` | `ADMIN_COMMANDS` | `{enabled: bool}`; при включении синхронизирует Twitch-награды |
| PATCH | `/vip/settings` | `ADMIN_COMMANDS` | размер пула, стоимость наград и длительность таймаутов |
| PATCH | `/7tv/status` | `ADMIN_COMMANDS` | включение/выключение механики 7TV |
| PATCH | `/7tv/settings` | `ADMIN_COMMANDS` | ID набора 7TV, размер пула и стоимость награды |
| POST | `/auth/logout` | любой вошедший | — |

CRUD ссылок канала находится в `/admin/links` и требует роль администратора.

Механика 7TV выключена по умолчанию. `SEVENTV_TOKEN` — отдельный JWT аккаунта
7TV `mishgan_sol`; обычный `TWITCH_TOKEN` не является токеном 7TV. Twitch
streamer-токен используется только для чтения активаций Channel Points,
управления наградой и возврата баллов при ошибке.

`POST /recommendations` при HTTP 200 возвращает `outcome` со значением
`created`, `voted` или `duplicate_vote`. Повторный голос сохраняет исходную
заметку и не вытесняет другой совет из лимита. При параллельных запросах
проверки повтора и лимита выполняются под блокировкой строки пользователя.
Для игры, которая уже была на стриме, API возвращает 409, при отсутствии
игры — 404, при некорректном вводе — 422.

Для добавления и удаления совета от чужого имени API дополнительно проверяет
`EDIT_TABLES`. Это право есть у редактора, администратора, стримера и владельца.
Форма позволяет выбрать пользователя по отображаемому имени, а его логин
передаётся в `user_login` в теле POST или в параметрах
DELETE. Если у инициатора нет права `RECOMMEND`, API отвечает 403 до записи.
Это касается в том числе service ban у всех ролей, кроме владельца,
и Twitch-бана у зрителя.

### Параллельные обновления игр

Ручные запросы IGDB и HLTB используют общий лимит
`BACKEND_GAME_REFRESH_LIMIT` (по умолчанию 2). Если эта игра уже обновляется,
API отвечает 409 с кодом `game_refresh_active`. При занятых местах для других
игр ответ 429 содержит `game_refresh_busy` и заголовок `Retry-After: 5`.
Отклонённый запрос в очередь не ставится. При запросе внешнего сервиса
соединение с БД освобождается.

При сохранении тегов игры и записи результатов ручного обновления IGDB/HLTB
ожидание каждой блокировки PostgreSQL ограничено двумя секундами в текущей
транзакции. При превышении лимита или взаимной блокировке API возвращает
409 с кодом `catalog_write_conflict`. Обновите карточку перед повтором.
Это ограничение не задаёт общее время запроса к внешнему сервису.

Оба лимита действуют на один процесс API. При запуске нескольких воркеров
суммарная нагрузка растёт пропорционально их числу. Для первого запуска
на небольшом VPS начните с одного воркера. Измерьте задержки, загрузку CPU
и число активных соединений до увеличения лимитов. Отдельные CLI-импорты
и бот в эти лимиты не входят. Массовые записи защищены
[блокировкой импорта](DATA_SOURCES.md#одновременные-импорты-каталога).

### Изменение тегов стрима

Редактор передаёт итоговый список `tags` и исходный набор `expected_tags`.
Если исходный набор уже изменился, API отвечает 409 с кодом
`stream_tags_changed`. Старые клиенты могут передавать только `tags`,
при этом проверка устаревших данных пропускается.

Ответ содержит `overrides` с полями `name` и `decision` для ручных добавлений,
исключений и сохранённых исторических тегов. Для имён из `reset_tags`
автоматический расчёт имеет приоритет над списком `tags`.
Подробности в [описании тегов стрима](DATABASE.md#теги-стрима).

## Администрирование

| Метод | Путь | Capability |
|---|---|---|
| GET | `/admin/users` | `MANAGE_EDITORS` |
| PATCH | `/admin/users/{user_id}/role` | `MANAGE_EDITORS`; staff-роли меняет только `owner` |
| GET | `/admin/audit` | `MANAGE_SERVICE_BAN` |
| POST | `/admin/users/{user_id}/restrictions` | `MANAGE_SERVICE_BAN` |
| DELETE | `/admin/users/{user_id}/restrictions/{restriction_id}` | `MANAGE_SERVICE_BAN` |

Администратор и стример могут менять роли между `editor` и `user`.
Только владелец может назначать и снимать роли `streamer` и `admin`.
Назначить или снять роль `owner` через API нельзя. После смены роли
или создания блокировки сервиса все сессии пользователя отзываются.

## Telegram post-stream

Префикс `/admin/telegram/post-stream`, доступ — `EDIT_TABLES` (editor и выше):

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/` | состояние выбранного стрима/поста, настройки и версия |
| GET | `/version` | версия выбранной задачи по `run_id` или последней задачи без параметра |
| POST | `/preview` | предпросмотр шаблона без публикации |
| PUT | `/target` | выбрать стрим/анонс |
| PATCH | `/settings` | изменить шаблон правки |
| POST | `/settings/reset` | сбросить шаблон |
| POST | `/publish` | опубликовать правку |
| POST | `/undo` | отменить правку |
| POST | `/restore` | восстановить исходный текст |
| POST | `/review` | зафиксировать результат ручной сверки без вызова Telegram |
| POST | `/check-vod` | принудительно проверить VOD |

Для `/review` нужны CSRF, `run_id`, `operation_id` и `outcome` со значением
`applied`, `not_applied` или `manual`. Операция должна принадлежать выбранной
задаче и ожидать сверки. Повторное или устаревшее решение возвращает 409.
При ручной правке поста разрешён только `manual`. В журнале доступны текст
и ссылки до и после правки, включая URL из скрытых ссылок.

Ручные команды ставятся в очередь. Пока задача занята или требует сверки,
смена цели, проверка VOD и конфликтующие команды возвращают 409.
Для состояний `queued`, `applying` и `needs_review` поле `activity_since`
в ответе GET содержит время начала текущего состояния в UTC, если оно известно.
Состояния очереди и восстановление описаны в [TELEGRAM.md](TELEGRAM.md).

## Пример (axios)

```ts
const api = axios.create({
  baseURL: "/api/v1",
  withCredentials: true,
  headers: { "X-CSRF-Token": readCookie("backend_csrf_token") ?? "" },
});

const me = await api.get("/auth/me");
const games = await api.get("/games", { params: { limit: 50, offset: 0 } });
```

Фронтенд использует Vite proxy `/api` → `http://127.0.0.1:8001`.
Типы генерируются командой `npm run gen:api` в
`frontend/src/api/schema.d.ts`.
