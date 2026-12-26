import os
from dotenv import load_dotenv


load_dotenv()

TWITCH_TOKEN = os.getenv("TWITCH_TOKEN")
TWITCH_ACCESS_TOKEN = TWITCH_TOKEN.removeprefix("oauth:") if TWITCH_TOKEN else None
TWITCH_REFRESH_TOKEN = os.getenv("TWITCH_REFRESH_TOKEN")
TWITCH_NICK = os.getenv("TWITCH_NICK")
TWITCH_CHANNEL = os.getenv("TWITCH_CHANNEL")


def _chat_delay_multiplier(value: str) -> float:
    try:
        multiplier = float(value)
    except ValueError:
        return 0.4
    return multiplier if 0 <= multiplier <= 1 else 0.4


CHAT_DELAY_MULTIPLIER = _chat_delay_multiplier(os.getenv("CHAT_DELAY_MULTIPLIER", "0.4"))

# Периодический список пользователей, подключённых к чату Tabula.
# Для Helix используется основной токен бота (аккаунт mishgan_sol), который
# должен быть авторизован со scope moderator:read:chatters.
TWITCH_CHATTERS_CHANNEL = os.getenv("TWITCH_CHATTERS_CHANNEL", "tabula").strip()
TWITCH_CHATTERS_MODERATOR_LOGIN = os.getenv(
    "TWITCH_CHATTERS_MODERATOR_LOGIN", "mishgan_sol"
).strip()
TWITCH_CHATTERS_SYNC_INTERVAL_SECONDS = max(
    60, int(os.getenv("TWITCH_CHATTERS_SYNC_INTERVAL_SECONDS", "600"))
)

# «Воровство випок»: настройки начального пула и наград. Их можно менять в
# .env до появления полноценной формы редактирования на странице VIP.
VIP_STEAL_SYNC_INTERVAL_SECONDS = max(
    5, int(os.getenv("VIP_STEAL_SYNC_INTERVAL_SECONDS", "15"))
)
VIP_STEAL_POOL_SIZE = max(1, int(os.getenv("VIP_STEAL_POOL_SIZE", "10")))
VIP_STEAL_BASE_REWARD_COST = max(
    1, int(os.getenv("VIP_STEAL_BASE_REWARD_COST", "10000"))
)
VIP_STEAL_20_COST = max(1, int(os.getenv("VIP_STEAL_20_COST", "1000")))
VIP_STEAL_40_COST = max(1, int(os.getenv("VIP_STEAL_40_COST", "2000")))
VIP_STEAL_60_COST = max(1, int(os.getenv("VIP_STEAL_60_COST", "3000")))
VIP_STEAL_80_COST = max(1, int(os.getenv("VIP_STEAL_80_COST", "4000")))
VIP_STEAL_20_TIMEOUT_SECONDS = max(
    1, int(os.getenv("VIP_STEAL_20_TIMEOUT_SECONDS", "60"))
)
VIP_STEAL_40_TIMEOUT_SECONDS = max(
    1, int(os.getenv("VIP_STEAL_40_TIMEOUT_SECONDS", "120"))
)
VIP_STEAL_60_TIMEOUT_SECONDS = max(
    1, int(os.getenv("VIP_STEAL_60_TIMEOUT_SECONDS", "180"))
)
VIP_STEAL_80_TIMEOUT_SECONDS = max(
    1, int(os.getenv("VIP_STEAL_80_TIMEOUT_SECONDS", "240"))
)

# 7TV: это JWT именно 7TV-аккаунта mishgan_sol, а не Twitch OAuth-токен.
# Функция добавления смайликов выключена в БД по умолчанию и не использует
# эту переменную, пока администратор не включит её на странице «7TV».
SEVENTV_TOKEN = os.getenv("SEVENTV_TOKEN")
SEVENTV_SYNC_INTERVAL_SECONDS = max(
    5, int(os.getenv("SEVENTV_SYNC_INTERVAL_SECONDS", "15"))
)
SEVENTV_POOL_SIZE = max(1, int(os.getenv("SEVENTV_POOL_SIZE", "20")))
SEVENTV_REWARD_COST = max(1, int(os.getenv("SEVENTV_REWARD_COST", "5000")))


def _parse_channels(value: str | None) -> list[str]:
    if not value:
        return []
    channels = []
    for token in value.split(","):
        token = token.strip()
        if not token:
            continue
        token = token.removeprefix("#")
        channels.append(token)
    return channels


def _parse_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [token.strip() for token in value.split(",") if token.strip()]


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on", "y"}


HLTB_AUTO_UPGRADE = _parse_bool(os.getenv("HLTB_AUTO_UPGRADE"), default=False)

# Можно подключаться сразу к нескольким каналам (IRC). Первый в списке — основной:
# для EventSub/статистики/анонсов. Второй и далее — только чат/команды.
_channels_from_env = _parse_channels(os.getenv("TWITCH_CHANNELS"))
if _channels_from_env:
    TWITCH_CHANNELS = _channels_from_env
else:
    TWITCH_CHANNELS = _parse_channels(TWITCH_CHANNEL) if TWITCH_CHANNEL else []

TWITCH_PRIMARY_CHANNEL = TWITCH_CHANNELS[0] if TWITCH_CHANNELS else TWITCH_CHANNEL

# Каналы, в которых бот отправляет сообщения через Send Chat Message API
# (появляется Chat Bot Badge). Пустое значение = функция выключена.
TWITCH_BOT_BADGE_CHANNELS = _parse_channels(os.getenv("TWITCH_BOT_BADGE_CHANNELS"))

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
IGDB_CLIENT_ID = os.getenv("IGDB_CLIENT_ID") or CLIENT_ID
IGDB_CLIENT_SECRET = os.getenv("IGDB_CLIENT_SECRET") or CLIENT_SECRET
BOT_ID = os.getenv("BOT_ID")
RAWG_API_KEY = os.getenv("RAWG_API_KEY")
GAMES_SHEET_URL = os.getenv("GAMES_SHEET_URL")
STREAM_RUNTIME_SAMPLE_SECONDS = int(os.getenv("STREAM_RUNTIME_SAMPLE_SECONDS", "60"))
STREAM_RUNTIME_OFFLINE_GRACE_SECONDS = max(
    STREAM_RUNTIME_SAMPLE_SECONDS * 2,
    int(os.getenv("STREAM_RUNTIME_OFFLINE_GRACE_SECONDS", "180")),
)
MEDIA_STORAGE_DIR = os.getenv("MEDIA_STORAGE_DIR", "storage/media_assets")
# Полная сверка архива в процессе бота (6 часов); ручной запуск —
# `python -m pipeline.orchestrator.sync_vods`.
TWITCH_VOD_ARCHIVE_SYNC_INTERVAL_SECONDS = int(
    os.getenv("TWITCH_VOD_ARCHIVE_SYNC_INTERVAL_SECONDS", "21600")
)
TWITCH_VOD_LIVE_SYNC_INTERVAL_SECONDS = max(
    900, int(os.getenv("TWITCH_VOD_LIVE_SYNC_INTERVAL_SECONDS", "900"))
)
TWITCH_CLIP_SYNC_INTERVAL_SECONDS = max(
    900, int(os.getenv("TWITCH_CLIP_SYNC_INTERVAL_SECONDS", "900"))
)
TWITCH_CLIP_OFFLINE_SYNC_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_OFFLINE_SYNC_INTERVAL_SECONDS", "21600"))
)
TWITCH_CLIP_BACKFILL_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_BACKFILL_INTERVAL_SECONDS", "86400"))
)
TWITCH_CLIP_BACKFILL_MAX_RUN_SECONDS = max(
    300, int(os.getenv("TWITCH_CLIP_BACKFILL_MAX_RUN_SECONDS", "3600"))
)
TWITCH_CLIP_METRICS_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_METRICS_INTERVAL_SECONDS", "3600"))
)
TWITCH_CLIP_LIVE_METRICS_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_LIVE_METRICS_INTERVAL_SECONDS", "3600"))
)
TWITCH_CLIP_METRICS_1_7_DAYS_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_METRICS_1_7_DAYS_INTERVAL_SECONDS", "21600"))
)
TWITCH_CLIP_METRICS_7_30_DAYS_INTERVAL_SECONDS = max(
    3600, int(os.getenv("TWITCH_CLIP_METRICS_7_30_DAYS_INTERVAL_SECONDS", "86400"))
)
TWITCH_CLIP_METRICS_30_180_DAYS_INTERVAL_SECONDS = max(
    3600,
    int(os.getenv("TWITCH_CLIP_METRICS_30_180_DAYS_INTERVAL_SECONDS", "604800")),
)
TWITCH_CLIP_METRICS_180_PLUS_DAYS_INTERVAL_SECONDS = max(
    3600,
    int(os.getenv("TWITCH_CLIP_METRICS_180_PLUS_DAYS_INTERVAL_SECONDS", "2592000")),
)
TWITCH_CLIP_FINAL_REFRESH_DELAY_SECONDS = max(
    720, int(os.getenv("TWITCH_CLIP_FINAL_REFRESH_DELAY_SECONDS", "720"))
)
TWITCH_CLIP_METRICS_BATCH_SIZE = max(
    20, min(100, int(os.getenv("TWITCH_CLIP_METRICS_BATCH_SIZE", "100")))
)

# =====================================================
# RUNTIME STATS: самосбор статистики стримов
# =====================================================
# Задержка перед пересчётом game_stats после конца стрима (11 минут: VOD и
# хвост событий уже пришли). Воркер живёт в процессе бота; CLI-догон —
# pipeline.orchestrator.aggregate_streams.
STREAM_STATS_AGGREGATION_DELAY_SECONDS = int(
    os.getenv("STREAM_STATS_AGGREGATION_DELAY_SECONDS", "660")
)
STREAM_STATS_WORKER_INTERVAL_SECONDS = int(
    os.getenv("STREAM_STATS_WORKER_INTERVAL_SECONDS", "30")
)
STREAM_STATS_WORKER_ENABLED = _parse_bool(
    os.getenv("STREAM_STATS_WORKER_ENABLED"), default=True
)
# Окно, в котором новый Twitch stream_id считается тем же эфиром (реконнект).
STREAM_RECONNECT_WINDOW_SECONDS = int(os.getenv("STREAM_RECONNECT_WINDOW_SECONDS", "660"))
# Стримы короче этого порога не агрегируются в game_stats (нет данных).
STREAM_MIN_AGGREGATE_SECONDS = int(os.getenv("STREAM_MIN_AGGREGATE_SECONDS", "60"))

# =====================================================
# CHAT LOG: сообщения чата основного канала
# =====================================================
# Пишется только основной канал (TWITCH_PRIMARY_CHANNEL). Остальные каналы из
# TWITCH_CHANNELS нужны только для проверок команд.
CHAT_LOG_ENABLED = _parse_bool(os.getenv("CHAT_LOG_ENABLED"), default=True)
# 0 = хранить бессрочно. Ночная чистка появляется только при значении > 0.
CHAT_LOG_RETENTION_DAYS = int(os.getenv("CHAT_LOG_RETENTION_DAYS", "0"))
CHAT_LOG_BATCH_SIZE = int(os.getenv("CHAT_LOG_BATCH_SIZE", "50"))
CHAT_LOG_FLUSH_SECONDS = int(os.getenv("CHAT_LOG_FLUSH_SECONDS", "5"))

# TwitchTracker остаётся страховкой и источником avg_viewers /
# followers_per_hour. Флаг позволяет отключить импорт, не удаляя код.
TWITCHTRACKER_IMPORT_ENABLED = _parse_bool(
    os.getenv("TWITCHTRACKER_IMPORT_ENABLED"), default=True
)
# TwitchTracker показывает время канала без зоны. Все его timestamp-поля
# переводятся в UTC по этому поясу, иначе TT и runtime расходятся на часы.
TWITCHTRACKER_TIMEZONE = os.getenv("TWITCHTRACKER_TIMEZONE", "Europe/Moscow").strip()

BOT_PREFIX = "!"
SIGN="MrDestructoid"
COOLDOWN = 60
# Bootstrap-идентификатор владельца. Роль хранится в users.role; env нужен,
# чтобы восстановить доступ, если роль случайно потеряна.
OWNER_TWITCH_USER_ID = os.getenv("OWNER_TWITCH_USER_ID", "137727939").strip()
OWNER_TWITCH_LOGIN = os.getenv("OWNER_TWITCH_LOGIN", "mishgan_sol").strip()

TWITCH_BAN_CHECK_TTL_SECONDS = int(os.getenv("TWITCH_BAN_CHECK_TTL_SECONDS", "600"))
TWITCH_BAN_SYNC_INTERVAL_SECONDS = int(os.getenv("TWITCH_BAN_SYNC_INTERVAL_SECONDS", "900"))
TWITCH_BAN_FAIL_OPEN = os.getenv("TWITCH_BAN_FAIL_OPEN", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Legacy-списки. Используются только одноразовым database/seed_roles.py и
# больше не участвуют в проверках прав. После seed их можно удалить из env.
ADMINS = ["mishgan_sol", "tabula", "orfeylefontu"]
ALLOWED_USERS = {"mishgan_sol", "tabula", "orfeylefontu", "eternalchilll", "wraith8", "kampacha", "angrys2l"}
RECOMMENDATIONS_LIMIT = int(os.getenv("RECOMMENDATIONS_LIMIT", "10"))
RECOMMENDATIONS_BANNED_USERS = {
    user.strip().casefold()
    for user in os.getenv("RECOMMENDATIONS_BANNED_USERS", "").split(",")
    if user.strip()
}
RECOMMENDATIONS_STREAMER_LOGIN = os.getenv("RECOMMENDATIONS_STREAMER_LOGIN", "tabula")
RECOMMENDATIONS_STREAMER_DISPLAY_NAME = os.getenv("RECOMMENDATIONS_STREAMER_DISPLAY_NAME", "Tabula")

# Логины аккаунтов, которым разрешён расширенный OAuth-вход на сайте
# (/auth/streamer/*) для получения «стримерского» токена с доп. scopes.
# Чтобы добавить ещё стримеров — либо перечисли их через запятую в env
# STREAMER_LOGINS, либо допиши логин в список ниже. Сравнение без учёта
# регистра (casefold).
STREAMER_LOGINS = _parse_csv(os.getenv("STREAMER_LOGINS")) or [RECOMMENDATIONS_STREAMER_LOGIN]
# Необязательный override. 0 = резолвить основного стримера по
# RECOMMENDATIONS_STREAMER_LOGIN из БД.
SHEETS_STREAMER_ID = int(os.getenv("SHEETS_STREAMER_ID", "0"))
RECOMMENDATION_SHEETS_SYNC_DEBOUNCE_SECONDS = int(os.getenv("RECOMMENDATION_SHEETS_SYNC_DEBOUNCE_SECONDS", "15"))

SPREADSHEET_NAME = "Tabula Streams"
GAMES_SHEET_NAME = "ИГРЫ"
STREAMS_SHEET_NAME = "СТРИМЫ"
RELEASES_SHEET_NAME = "РЕЛИЗЫ"
RECOMMENDATIONS_SHEET_NAME = "СОВЕТЫ"
BOT_INFO_SHEET_NAME = "БОТ"
MOVIES_SHEET_NAME = "ФИЛЬМЫ"
COMMANDS_SHEET_NAME = "КОМАНДЫ"


# =====================================================
# TELEGRAM: правка анонсов стримов при появлении записи
# =====================================================
# Пакет telegram/ читает эти переменные напрямую, импортируя модуль
# (config.settings), а не отдельный telegram.settings, — так же, как это
# делают services/* и runtime/*.

# Главный переключатель. Пока выключен — ни long-poll, ни правки постов.
TELEGRAM_ENABLED = _parse_bool(os.getenv("TELEGRAM_ENABLED"), default=False)
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Один канал: @username или -100xxxxxxxxxx. Несколько — фаза 2.
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID")

# Как часто поллер опрашивает БД на предмет задач с check_at <= now().
TELEGRAM_VOD_POLL_INTERVAL_SECONDS = int(os.getenv("TELEGRAM_VOD_POLL_INTERVAL_SECONDS", "60"))

# Повторы при ошибках инфраструктуры и пока Twitch публикует VOD в архив.
TELEGRAM_VOD_MAX_ATTEMPTS = int(os.getenv("TELEGRAM_VOD_MAX_ATTEMPTS", "5"))

# Если трансляция падала и broadcast перезапускался — насколько поздно
# предыдущий стрим ещё считается частью того же анонса.
TELEGRAM_REBIND_WINDOW_MINUTES = int(os.getenv("TELEGRAM_REBIND_WINDOW_MINUTES", "180"))

# Домены, на которые смотрим в тексте поста при поиске анонса.
TELEGRAM_LINK_DOMAINS = _parse_csv(os.getenv("TELEGRAM_LINK_DOMAINS")) or ["twitch.tv"]

# Ссылка на канал выводится из TWITCH_PRIMARY_CHANNEL, чтобы не дублировать
# её в .env и не разъехаться с фактическим каналом стримов.
TELEGRAM_CHANNEL_URL = (
    f"https://twitch.tv/{TWITCH_PRIMARY_CHANNEL.casefold()}" if TWITCH_PRIMARY_CHANNEL else None
)
