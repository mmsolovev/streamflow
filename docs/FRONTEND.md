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
npm run check:api  # проверить типы без перезаписи
npm run gen:api:file  # openapi.json -> src/api/schema.d.ts
npm run gen:api    # типы напрямую с локального API на порту 8001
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

В режиме Sandbox Vite подключает `frontend/sandbox/index.ts`. В этой же папке
лежат панели симуляторов и их стили. Обычная сборка не импортирует эту точку входа.

### Компоненты разделов

- В `features/lotto/` хук `useLottoState` отвечает за опрос с ETag. `Board`
  управляет раундом и историей, `Award` отображает приз, `DemoControls`
  доступен только в Sandbox.
- В `features/events/` находятся секции итогов года. Запрос клипов в
  `Results` можно повторить отдельно от загрузки основной статистики.
- В `features/telegramPostEdit/` модуль `template.ts` преобразует настройки
  и сегменты шаблона. `TemplateComposer` управляет перетаскиванием,
  `TelegramMessageMock` отображает подготовленный предпросмотр.

## Роуты

| Путь | Компонент | Статус |
|---|---|---|
| `/`, `/tabula` | `Navigate → /tabula/streams` | вход на страницу канала |
| `/tabula/games` | `StatsPage section="games"` | |
| `/tabula/games/:gameId` | `GameDetailPage` | |
| `/tabula/streams` | `StatsPage section="streams"` | |
| `/tabula/calendar` | `StatsPage section="calendar"` | месячная сетка стримов, релизов и праздников |
| `/tabula/releases` | `StatsPage section="releases"` | |
| `/tabula/recs` | `StatsPage section="recommendations"` | |
| `/tabula/movies` | `StatsPage section="movies"` | |
| `/tabula/hltb` | `StatsPage section="hltb"` | |
| `/tabula/recordings` | `MediaPage section="recordings"` | |
| `/tabula/clips` | `MediaPage section="clips"` | |
| `/tabula/commands`, `/tabula/commands/:commandName` | `BotPage`, `BotCommandDetailPage` | |
| `/tabula/logs` | `BotPage section="logs"` | после входа |
| `/tabula/ng2027` | `RecapPage` | итоги 2026 года и редактируемая нарезка YouTube |
| `/tabula/lotto` | `LottoPage` | билеты, розыгрыш, история и временные VIP |
| `/tabula/admin` | `ProtectedRoute → /tabula/admin/management` | admin |
| `/tabula/admin/management` | `AdminPage section="management"` | admin |
| `/tabula/admin/connections` | `AdminPage section="connections"` | admin |
| `/tabula/admin/telegram` | `AdminPage section="telegram"` | admin |
| `/tabula/admin/links` | `AdminPage section="links"` | admin |
| `/tabula/admin/vip`, `/tabula/admin/7tv` | `BotPage` | admin |
| `/tabula/privacy` | `PrivacyPage` | публичный |
| `*` | `NotFoundPage` | |

Названия групп используются в навигации. Старые адреса страниц, например
`/streams` и `/media/clips`, перенаправляются на новые с сохранением параметров и якоря.
Маршруты API по-прежнему находятся под `/api/v1`.

В `src/config/nav.ts` включены вкладки «Статистика», «Бот», «Медиа» и
«Ивенты» и «Интерактив». В «Медиа» доступны
«Записи» и «Клипы»; медиакарточки на широком экране показываются по пять в
ряду. Клипы по умолчанию показываются за неделю и сортируются по просмотрам;
фильтры доступны по игре и автору. Twitch-плеер запускается кликом по обложке.
Игра ведёт на её страницу, дата — к соответствующему стриму. Разделы статистики:
`games`, `streams`, `releases`, `recommendations`, `movies`, `hltb`, `calendar`. Раздел бота:
`commands` (реестр `bot_commands`; список и подробная страница фильтруются по
минимальному уровню доступа команды). Админ-разделы:
`management`, `connections`, `telegram`, `links`; Telegram-подразделы — `start`,
`during`, `end` (по умолчанию `end`).

`ProtectedRoute requireAdmin` проверяет `is_admin`/capabilities из
`/auth/me`; при отсутствии сессии отправляет на Twitch OAuth.

В «Управлении» доступны матрица возможностей ролей и список пользователей с
поиском и фильтром. Варианты смены роли приходят из API для каждого
пользователя. Смена требует подтверждения и отзывает действующие сессии
этого пользователя.

История лото выводит по 20 победителей. Кнопки «Старее» и «Новее»
переключают страницы без повторной загрузки билетов. При ответе 304
клиент сохраняет текущий раунд и результаты поиска.

### Сверка VIP лото

Откройте `/tabula/lotto`. Последний победитель отображается над билетами,
предыдущие — в истории. Решение доступно владельцу и стримеру.

Если победитель уже VIP, бот оставляет решение ведущему. Приз остаётся
невыданным, срок существующей роли не меняется. При покупке или попытке
кражи действующим VIP бот возвращает баллы до броска и штрафа.

Если видите «VIP на сверке», проверьте канал, участника и источник роли на Twitch.
Само наличие VIP не доказывает, что роль выдана за лото.

- **Подтвердить приз** возвращает автоматическое снятие в исходный срок.
  Если срок прошёл, бот проверит роль при ближайшей обработке и снимет её,
  если она есть. Подтверждение не выдаёт VIP заново.
- **Управлять вручную** окончательно отключает снятие по этому билету.
  На Twitch ничего не меняется. Используйте этот вариант для постоянной роли
  или если происхождение VIP установить не удалось.

Перед ручной заменой действующего призового VIP на постоянный сначала
переведите билет на ручное управление и дождитесь соответствующей отметки.
Бот не может отличить снятие и повторную выдачу между двумя проверками.
При конфликте версий проверьте обновлённый статус перед повторным решением.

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

Типы ответов генерируются из OpenAPI в `src/api/schema.d.ts`.
Для обновления [обоих файлов контракта](API.md#проверка-контракта-openapi)
используйте из корня `python -m tests.openapi --write` и
`npm --prefix frontend run gen:api:file`. Не редактируйте их вручную.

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
| `calendar` | `#63d7c2` | `#152123` | `#1d2d30` |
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
- `e2e/sandbox.spec.ts` отдельно запускает Vite в режиме Sandbox на локальном
  порту с отключённым прокси. Тест перехватывает обращения к API и проверяет
  загрузку `/dev` с демонстрационными данными и локального аватара.
- В сценариях основного приложения импортируйте `test` и `expect` из `./fixtures.ts`.
  Каждый тест получает отдельный набор данных. Внешние HTTP-запросы
  блокируются, неизвестные запросы API и отсутствие CSRF-заголовка при
  записи приводят к ошибке теста.
- Перед коммитом: `npm run lint`, `npm run typecheck`, `npm test`.

## Оформление никнеймов

Для имени пользователя используйте [UserName](../frontend/src/components/entity/UserName.tsx).
Передайте отображаемое имя как содержимое, а логин в `login`. Для билета лото
передайте `ticket`, для автора клипа — `creator`, для участника списка VIP — `twitchId`.
Компонент начинает загрузку около видимой области, объединяет запросы по 50 ключей
и переиспользует данные через TanStack Query. При недоступности API текст остаётся видимым.

Режим выбирается в меню профиля и сохраняется в этом браузере отдельно для Sandbox.
По умолчанию используется активная раскраска 7TV, затем цвет Twitch или обычный текст.
Текстуры статичны, сложные эффекты упрощены. При печати и в режиме принудительных
цветов используется обычный текст. Значения полей ввода, системные диалоги, подсказки
и имена внутри произвольного текста сообщений остаются текстовыми.
