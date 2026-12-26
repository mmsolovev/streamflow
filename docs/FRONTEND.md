# Фронтенд

`frontend/` — React 19 + TypeScript + Vite + Tailwind CSS 4. Данные — из
`/api/v1` через axios, состояние сервера — TanStack Query, роутинг —
React Router v7.

## Запуск и проверки

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173
npm run build      # tsc -b && vite build
npm run lint       # oxlint
npm run typecheck  # tsc -b
npm test           # vitest run (только src/**/*.test.ts)
npm run test:e2e   # playwright
npm run gen:api    # OpenAPI -> src/api/schema.d.ts
```

Для production не запускайте `npm run dev`: это Vite dev-сервер с HMR и
локальным proxy. Production-сборка выполняется командой `npm run build` и
отдаётся Caddy из `frontend/Dockerfile`; полный запуск выполняется из корня
проекта командой `docker compose up -d --build`.

Vite проксирует `/api` на `http://127.0.0.1:8001`; путь API по умолчанию —
`/api/v1` (`VITE_API_BASE_URL`). Запросы идут с `withCredentials: true`.

## Структура

```
src/
  api/          axios-клиент, CSRF, пагинация, сгенерированные OpenAPI-типы
  app/          QueryClient
  components/
    entity/     таблицы/ячейки сущностей (игры, стримы, участники, теги)
    layout/     TopBar, SectionBar, SectionPanel, AdminPanel
    ui/         кнопки, фильтры, пагинация, скелетоны, диалоги
  config/       nav.ts, socials.ts
  features/     games, streams, releases, recommendations, hltb, media, auth,
                meta, telegramPostEdit — api + hooks + view
  hooks/        useOffset, useTableSort, useDebouncedValue, useFocusGameRow
  lib/          format, tags, recommenders, games, csrf, apiError, cn
  pages/        StatsPage, GameDetailPage, AdminPage, PlaceholderPage,
                PrivacyPage, NotFoundPage
  styles/       подключение шрифтов
  types/        прикладные типы
e2e/            Playwright
```

Правило: сетевые вызовы — в `features/*/api.ts`, React Query — в
`features/*/use*.ts`, презентация — в `*View.tsx`/`*Table.tsx`, общие
компоненты — в `components/`.

## Роуты

| Путь | Компонент | Статус |
|---|---|---|
| `/` | `Navigate → /games` | |
| `/stats/*` | `Navigate → /games` | legacy-редирект |
| `/games` | `StatsPage section="games"` | готово |
| `/games/:gameId` | `GameDetailPage` | готово |
| `/streams` | `StatsPage section="streams"` | готово |
| `/releases` | `StatsPage section="releases"` | готово |
| `/recommendations` | `StatsPage section="recommendations"` | готово |
| `/movies` | `StatsPage section="movies"` | готово |
| `/hltb` | `StatsPage section="hltb"` | готово |
| `/media/recordings` | `MediaPage section="recordings"` | готово |
| `/media/clips` | `MediaPage section="clips"` | готово |
| `/bot/commands` | `BotPage section="commands"` | готово |
| `/bot/commands/:commandName` | `BotCommandDetailPage` | готово |
| `/events` | `PlaceholderPage` | заглушка |
| `/interactive` | `PlaceholderPage` | заглушка |
| `/admin` | `ProtectedRoute → /admin/management` | admin |
| `/admin/management` | `AdminPage section="management"` | admin |
| `/admin/connections` | `AdminPage section="connections"` | admin |
| `/admin/telegram` | `AdminPage section="telegram"` | admin |
| `/admin/links` | `AdminPage section="links"` | admin |
| `/privacy` | `PrivacyPage` | публичный |
| `*` | `NotFoundPage` | |

Навигация описана в `src/config/nav.ts`: вкладки «Статистика», «Бот» и
«Медиа» включены, «Ивенты»/«Интерактив» выключены. В «Медиа» доступны
«Записи» и «Клипы»; медиакарточки на широком экране показываются по пять в
ряду. Клипы по умолчанию показываются за неделю и сортируются по просмотрам;
фильтры доступны по игре и автору. Twitch-плеер запускается кликом по обложке.
Игра ведёт на её страницу, дата — к соответствующему стриму. Разделы статистики:
`games`, `streams`, `releases`, `recommendations`, `movies`, `hltb`. Раздел бота:
`commands` (реестр `bot_commands`; список и подробная страница фильтруются по
минимальному уровню доступа команды). Админ-разделы:
`management`, `connections`, `telegram`, `links`; Telegram-подразделы — `start`,
`during`, `end` (по умолчанию `end`).

`ProtectedRoute requireAdmin` проверяет `is_admin`/capabilities из
`/auth/me`; при отсутствии сессии отправляет на Twitch OAuth.

## Вход и Политика конфиденциальности

- `/privacy` (`src/pages/PrivacyPage.tsx`) — публичная страница политики
  конфиденциальности, доступна без входа и без боковой панели разделов.
- Ссылка на политику живёт в левом нижнем углу `SectionPanel` (на широких
  экранах) и в подвале `AppLayout` (`md:hidden`) — на узких экранах.
- Для неавторизованных `AuthControls` рендерит `LoginMenu`: кнопка
  «Войти через Twitch» раскрывает выпадающий лист с кнопкой «Войти» и
  галочкой согласия. Пока галочка не отмечена, «Войти» заблокирована;
  ссылка на политику открывается в новой вкладке. Закрытие — `Escape` или
  клик вне листа.
- `RecommendGameModal` (предложение игры) использует тот же гейт: вход
  заблокирован, пока не отмечено согласие, ссылка на политику открывается в
  новой вкладке.

## API-клиент

`src/api/client.ts`:

- базовый URL — `VITE_API_BASE_URL` или `/api/v1`;
- для `POST/PATCH/PUT/DELETE` подставляет `X-CSRF-Token` из cookie
  `backend_csrf_token`;
- массивы сериализует как `filters=a&filters=b` (FastAPI не понимает `[]`);
- ошибки приводит к `ApiError` (`src/lib/apiError.ts`).

Типы ответов генерируются из OpenAPI в `src/api/schema.d.ts`
(`npm run gen:api`); файл не редактировать вручную.

## Дизайн-токены

Шрифты: `Montserrat` (`--font-sans`) и `Orbitron` (`--font-social`, соцкнопки и
брендированные ссылки сервисов).

Базовая палитра (`:root` в `src/index.css`):

| Токен | Значение |
|---|---|
| `--topbar-bg` | `#282828` |
| `--page-bg` | `#15161a` |
| `--section-bg` | `#1b1c21` |
| `--card-bg` | `#222329` |
| `--text` | `#e8eaed` |
| `--text-muted` | `#9aa0a6` |
| `--accent` | `#9aa0a6` |

Палитра разделов задаётся через `data-section`:

| Раздел | Accent | Section bg | Card bg |
|---|---|---|---|
| `games` | `#55c366` | `#1a1f1d` | `#222927` |
| `streams` | `#9152f8` | `#1f1f23` | `#26262c` |
| `releases` | `#c8b84a` | `#201f17` | `#2a291f` |
| `recommendations` | `#5bbdf4` | `#171c22` | `#1f262e` |
| `movies` | `#ff5500` | `#211a16` | `#2d211b` |
| `commands` | `#a970ff` | `#18171f` | `#24212e` |
| `admin` | `#7f8ea3` | `#1a1c21` | `#23262d` |
| `hltb` | `#bf1313` | `#1c1b1b` | `#292525` |
| `recordings` | `#b69cff` | `#1d1a27` | `#282433` |
| `clips` | `#39d3c4` | `#17211f` | `#202c29` |
| `telegram` | `#2aabee` | `#171d21` | `#242d33` |

Фирменные цвета внешних сервисов хранятся в CSS-токенах `--brand-*` в
`src/index.css`; используй их для ссылок и интеграций вместо локальных
хардкодов:

| Токен | Сервис | Цвет |
|---|---|---|
| `--brand-telegram` | Telegram | `#2aabee` |
| `--brand-twitch` | Twitch | `#994cff` |
| `--brand-youtube` | YouTube | `#ff0000` |
| `--brand-boosty` | Boosty | `#f15f2c` |
| `--brand-discord` | Discord | `#5865f2` |

Новые цвета/отступы добавляй токенами в `index.css`, а не хардкодом в
компонентах. Для классов используется `cn()` (`clsx` + `tailwind-merge`).

## Тесты

- `npm test` — Vitest, окружение `node`, только чистые функции/модули из
  `src/**/*.test.ts`.
- `npm run test:e2e` запускает Playwright в установленном Chrome. Нужен
  свободный порт `127.0.0.1:15173`. Тестовый Vite запускается и закрывается
  автоматически, без загрузки файлов окружения и без прокси к FastAPI.
  PostgreSQL, Twitch OAuth и рабочие токены для запуска не нужны.
- В браузерных сценариях импортируйте `test` и `expect` из `./fixtures.ts`.
  Каждый тест получает отдельный набор данных. Внешние HTTP-запросы
  блокируются, неизвестные запросы API и отсутствие CSRF-заголовка при
  записи приводят к ошибке теста.
- Перед коммитом: `npm run lint`, `npm run typecheck`, `npm test`.
