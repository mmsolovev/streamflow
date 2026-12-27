import asyncio
import importlib
import json
import re
import subprocess
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timedelta

from howlongtobeatpy import HowLongToBeat, HowLongToBeatEntry
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import contains_eager, joinedload

from config.settings import HLTB_AUTO_UPGRADE
from services import hltb_workers
from services.shared_requests import shared_read
from utils.time_utils import utc_now_naive
from database.db import AsyncSessionLocal, limit_editor_lock_wait
from database.models import Game, GameAlias, GameMetadataHLTB, GameMetadataIGDB
from pipeline.ingest.igdb_api import fetch_igdb_metadata
from pipeline.load.load_game_meta import apply_hltb_patch, apply_igdb_patch
from pipeline.transform.recommendations_transform import normalize_recommendation_name
from services.twitch_service import get_current_game
from utils.logger import get_logger
from utils.time_format import format_hours_minutes

logger = get_logger("services.hltb")

HLTB_COMMAND_DESCRIPTION = (
    "!hltb [игра] — примерное время прохождения по HowLongToBeat; "
    "без аргумента — текущая игра стрима"
)
HLTB_MAX_AGE = timedelta(days=30)
HLTB_RELEASE_WINDOW = timedelta(days=7)
HLTB_REFRESH_RETRY = timedelta(days=1)
_refresh_tasks: dict[int, asyncio.Task] = {}


def hltb_refresh_due(synced_at: datetime | None, last_attempt: datetime | None) -> bool:
    now = utc_now_naive()
    return (synced_at is None or synced_at <= now - HLTB_MAX_AGE) and (
        last_attempt is None or last_attempt <= now - HLTB_REFRESH_RETRY
    )


def schedule_hltb_refresh(game_id: int) -> None:
    if game_id in _refresh_tasks or len(_refresh_tasks) >= 2:
        return
    task = asyncio.create_task(refresh_stale_hltb(game_id), name=f"hltb-refresh-{game_id}")
    _refresh_tasks[game_id] = task
    task.add_done_callback(lambda _: _refresh_tasks.pop(game_id, None))

NON_GAME_CATEGORIES = {
    "just chatting",
    "irl",
    "special events",
    "games + demos",
    "retro",
    "variety",
    "talk shows & podcasts",
    "art",
    "music",
    "science & technology",
}

MIN_SIMILARITY = 0.60
HLTB_REQUEST_TIMEOUT_SECONDS = 20
HLTB_UPGRADE_COOLDOWN_SECONDS = 3600

_HLTB_LAST_UPGRADE_AT = 0.0

_HLTB_SUBMODULES = (
    "HTMLRequests",
    "JSONResultParser",
    "HowLongToBeatEntry",
    "HowLongToBeat",
)

_CATEGORY_LABELS = [
    ("Сюжет:", "hltb_main_story"),
    ("Сюжет+Доп:", "hltb_main_extra"),
    ("Полное:", "hltb_completionist"),
    ("Кооп:", "hltb_coop"),
    ("Мультиплеер:", "hltb_multiplayer"),
]

_ROMAN_TO_ARABIC = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}

_NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
    "twenty": "20",
}


def is_non_game_category(name: str | None) -> bool:
    if not name:
        return True
    return " ".join(name.casefold().split()) in NON_GAME_CATEGORIES


def _sanitize(name: str) -> str:
    sanitized = re.sub(r"[^\w\s:+'\-.]", " ", name, flags=re.UNICODE)
    return " ".join(sanitized.split())


def _strip_subtitle(name: str) -> str | None:
    for sep in (" -- ", " – ", " - ", ": ", " — "):
        if sep in name:
            return name.split(sep, 1)[0].strip()
    return None


def _zero_to_none(value):
    if value is None:
        return None
    if isinstance(value, float):
        return value if value != 0.0 else None
    if isinstance(value, int):
        return value if value != 0 else None
    return value


def _pick_best_match(results: list[HowLongToBeatEntry]) -> HowLongToBeatEntry | None:
    if not results:
        return None
    best = max(results, key=lambda item: item.similarity)
    return best if best.similarity >= MIN_SIMILARITY else None


def _search_hltb(query: str) -> HowLongToBeatEntry | None:
    client = HowLongToBeat()
    seen_ids: set[int] = set()
    candidates: list[HowLongToBeatEntry] = []

    queries = [query]
    sanitized = _sanitize(query)
    if sanitized and sanitized != query and sanitized not in queries:
        queries.append(sanitized)

    base = _strip_subtitle(query)
    if base and base not in queries:
        queries.append(base)

    for q in queries:
        results = client.search(q, similarity_case_sensitive=False)
        if results is None:
            raise ConnectionError(f"HLTB request failed for {q!r}")
        for r in results:
            if r.game_id not in seen_ids:
                seen_ids.add(r.game_id)
                candidates.append(r)

    return _pick_best_match(candidates)


def _build_hltb_patch(entry: HowLongToBeatEntry) -> dict:
    return {
        "hltb_id": str(entry.game_id),
        "hltb_name": entry.game_name,
        "hltb_main_story": _zero_to_none(entry.main_story),
        "hltb_main_extra": _zero_to_none(entry.main_extra),
        "hltb_completionist": _zero_to_none(entry.completionist),
        "hltb_all_styles": _zero_to_none(entry.all_styles),
        "hltb_coop": _zero_to_none(entry.coop_time),
        "hltb_multiplayer": _zero_to_none(entry.mp_time),
        "hltb_review_score": _zero_to_none(entry.review_score),
    }


def _run_pip_upgrade_hltb() -> bool:
    """Upgrade the howlongtobeatpy package in the current interpreter."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "--quiet", "howlongtobeatpy"],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return result.returncode == 0
    except Exception:
        return False


def _reload_hltb_modules() -> bool:
    """Re-import howlongtobeatpy fresh from disk after an in-place upgrade."""
    try:
        import howlongtobeatpy

        for sub in _HLTB_SUBMODULES:
            name = f"howlongtobeatpy.{sub}"
            if name in sys.modules:
                importlib.reload(sys.modules[name])
        importlib.reload(howlongtobeatpy)
        globals()["HowLongToBeat"] = howlongtobeatpy.HowLongToBeat
        globals()["HowLongToBeatEntry"] = howlongtobeatpy.HowLongToBeatEntry
        return True
    except Exception as exc:
        logger.warning("howlongtobeatpy reload failed: %s", exc)
        return False


async def _maybe_upgrade_hltb_lib() -> bool:
    """Best-effort auto-upgrade on request failures, once per cooldown."""
    global _HLTB_LAST_UPGRADE_AT
    if not HLTB_AUTO_UPGRADE:
        return False
    now = time.monotonic()
    if now - _HLTB_LAST_UPGRADE_AT < HLTB_UPGRADE_COOLDOWN_SECONDS:
        return False
    _HLTB_LAST_UPGRADE_AT = now

    logger.warning("howlongtobeatpy: request failures detected, attempting auto-upgrade")
    if not await asyncio.to_thread(_run_pip_upgrade_hltb):
        logger.warning("howlongtobeatpy: auto-upgrade failed")
        return False
    if not await asyncio.to_thread(_reload_hltb_modules):
        logger.warning("howlongtobeatpy: upgraded but reload failed; new version will apply on restart")
        return False
    logger.info("howlongtobeatpy: upgraded and reloaded")
    return True


async def _search_hltb_with_retries(query: str) -> tuple[HowLongToBeatEntry | None, bool]:
    key = " ".join(query.casefold().split())
    return await shared_read("hltb-name", key, lambda: _search_with_retries(query))


async def _search_with_retries(query: str) -> tuple[HowLongToBeatEntry | None, bool]:
    """
    Search HLTB with retries on connection errors.

    Returns (entry, service_ok). service_ok=False means the request itself
    failed (network / outage); True means HLTB responded but without a match.
    """
    service_error = False
    upgraded = False
    for attempt in range(1, 4):
        try:
            entry = await hltb_workers.lookup(
                "name", query, lambda: _search_hltb(query),
                timeout=HLTB_REQUEST_TIMEOUT_SECONDS,
            )
            return entry, True
        except TimeoutError:
            return None, False
        except ConnectionError:
            service_error = True
            if not upgraded:
                upgraded = await _maybe_upgrade_hltb_lib()
            if attempt < 3:
                await asyncio.sleep(2.0 * attempt)
        except Exception:
            service_error = True
            break

    return None, not service_error


def _build_message(title: str, meta: GameMetadataHLTB) -> str | None:
    times = _format_times(meta)
    if not times:
        return None
    return f"Прохождение {title} по HowLongToBeat: {times}"


def _format_times(meta: GameMetadataHLTB) -> str:
    parts = []
    all_styles = format_hours_minutes(_zero_to_none(meta.hltb_all_styles))
    if all_styles:
        parts.append(all_styles)

    for label, field in _CATEGORY_LABELS:
        value = format_hours_minutes(_zero_to_none(getattr(meta, field)))
        if value:
            parts.append(f"{label} {value}")

    return " | ".join(parts)


def _canonicalize(value: str | None) -> str:
    """Normalize name like games lookup does: roman numerals and number
    words to arabic digits ("Unravel Two" == "UNRAVEL 2")."""
    if not value:
        return ""
    normalized = " ".join(value.casefold().split())
    normalized = re.sub(r"[^\w\s]", " ", normalized)
    tokens = []
    for token in normalized.split():
        canonical = _ROMAN_TO_ARABIC.get(token, token)
        tokens.append(_NUMBER_WORDS.get(canonical, canonical))
    return " ".join(tokens)


async def _find_game(query: str, *, session=None) -> Game | None:
    canonical_query = _canonicalize(query)

    async with (nullcontext(session) if session is not None else AsyncSessionLocal()) as session:
        result = await session.execute(
            select(Game)
            .options(joinedload(Game.hltb_metadata))
            .outerjoin(GameAlias, GameAlias.game_id == Game.id)
            .where(
                (Game.name == query)
                | (GameAlias.normalized_alias == normalize_recommendation_name(query))
            )
            .limit(1)
        )
        row = result.scalars().first()
        if row is not None:
            return row

        if not canonical_query:
            return None

        # Only the canonical name comparison needs the whole catalogue.
        names = (await session.execute(select(Game.id, Game.name))).all()
        matches = [game.id for game in names if _canonicalize(game.name) == canonical_query]
        if not matches:
            return None
        result = await session.execute(
            select(Game).outerjoin(Game.hltb_metadata)
            .options(contains_eager(Game.hltb_metadata))
            .where(Game.id.in_(matches))
            .order_by(GameMetadataHLTB.game_id.is_(None), Game.id)
            .limit(1)
        )
        return result.scalars().first()


async def _resolve_game(
    session, query: str, entry: HowLongToBeatEntry, existing_game, *, allow_create: bool
) -> Game | None:
    """
    Pick the Game row to enrich: reuse the DB row that already owns the HLTB
    entry (avoids duplicates when the user typed another name for the same
    game, e.g. "Gothic Remake" vs "Gothic 1 Remake").

    A new row is only created for authoritative names (Twitch category).
    Chat-typed queries must never add rows to `games` — otherwise
    "!hltb UNRAVEL 2" would create a junk game next to "Unravel Two".
    """
    if existing_game is not None:
        return await session.get(Game, existing_game.id)

    holder_id = (
        await session.execute(
            select(GameMetadataHLTB.game_id)
            .where(GameMetadataHLTB.hltb_id == str(entry.game_id))
            .limit(1)
        )
    ).scalar_one_or_none()
    if holder_id is not None:
        held = await session.get(Game, holder_id)
        if held is not None:
            return held

    if not allow_create:
        return None

    from pipeline.load.load_recommendations import create_game

    return await create_game(session, name=query)


async def _fetch_enrichment(query: str):
    try:
        return await fetch_igdb_metadata(query)
    except Exception:
        return None


async def _apply_igdb_enrichment(session, game_id: int, igdb_meta) -> None:
    if igdb_meta is None:
        return

    igdb_id = str(igdb_meta.source_game_id)
    holder_game_id = (
        await session.execute(
            select(GameMetadataIGDB.game_id).where(
                GameMetadataIGDB.igdb_id == igdb_id,
                GameMetadataIGDB.game_id != game_id,
            )
        )
    ).scalar_one_or_none()

    igdb_score = None
    raw_payload_data = None
    if igdb_meta.source_payload:
        try:
            raw_payload_data = json.loads(igdb_meta.source_payload)
            payload_score = raw_payload_data.get("total_rating")
            if payload_score is not None:
                igdb_score = float(payload_score)
        except (TypeError, ValueError, json.JSONDecodeError):
            raw_payload_data = None
            igdb_score = None

    fields = {
        "igdb_name": igdb_meta.title,
        "release_date": igdb_meta.release_date,
        "steam_url": igdb_meta.steam_url,
        "igdb_score": igdb_score,
        "description_en": igdb_meta.description_short,
        "cover_url": igdb_meta.cover_url,
        "raw_payload": raw_payload_data,
        "synced_at": utc_now_naive(),
    }
    if holder_game_id is None:
        fields["igdb_id"] = igdb_id
    igdb_patch = {key: value for key, value in fields.items() if value not in (None, "")}
    if igdb_patch:
        await apply_igdb_patch(session, game_id=game_id, patch=igdb_patch)


async def _store_and_return(
    query: str, existing_game=None, *, allow_create: bool = False
) -> tuple[str | None, str | None]:
    """
    Fetch HLTB (+IGDB enrichment) for a game, write everything to the DB,
    and return (success_message, error_message).

    existing_game - the Game row already present in our DB (may have empty
    HLTB metadata); otherwise the game is created in the DB first, but only
    when allow_create is True. Without allow_create an unmatched query is
    answered without touching the DB.
    """
    entry, service_ok = await _search_hltb_with_retries(query)
    if entry is None:
        if service_ok:
            return None, f"Не удалось найти информацию по игре «{query.strip()}»"
        return None, "Сервис HowLongToBeat сейчас недоступен"

    patch = _build_hltb_patch(entry)

    # An unknown chat name must not trigger an IGDB query or create a row.
    if existing_game is None and not allow_create:
        async with AsyncSessionLocal() as session:
            existing_game = await _resolve_game(session, query, entry, None, allow_create=False)
        if existing_game is None:
            meta = GameMetadataHLTB(**patch)
            message = _build_message(meta.hltb_name or query, meta)
            if message is None:
                return None, f"Не удалось найти информацию по игре «{query.strip()}»"
            return message, None

    igdb_meta = await _fetch_enrichment(query)
    async with AsyncSessionLocal() as session:
        game = await _resolve_game(session, query, entry, existing_game, allow_create=allow_create)
        if game is None:
            return None, f"Не удалось найти информацию по игре «{query.strip()}»"
        game_id = int(game.id)
        await apply_hltb_patch(session, game_id=game_id, patch={**patch, "synced_at": utc_now_naive()})
        await _apply_igdb_enrichment(session, game_id, igdb_meta)

        await session.commit()

        meta = await session.get(GameMetadataHLTB, game_id)

    if meta is None:
        return None, f"Не удалось найти информацию по игре «{query.strip()}»"

    message = _build_message(meta.hltb_name or query, meta)
    if message is None:
        return None, f"Не удалось найти информацию по игре «{query.strip()}»"

    return message, None


def clean_user_query(game: str) -> str:
    return game.strip().strip('"').strip("«»").strip()


async def get_hltb_info(
    game: str | None, *, allow_create: bool = False, refresh_stale: bool = True,
) -> str:
    """Full response message for the !hltb command.

    allow_create=True lets an unmatched name create a `games` row. It must
    only be used for authoritative names (Twitch category); a name typed in
    chat must never be persisted.
    """
    if not game:
        game = await get_current_game()
        if not game:
            return "Не удалось определить текущую категорию стрима"

        if is_non_game_category(game):
            return HLTB_COMMAND_DESCRIPTION
        allow_create = True
    else:
        game = clean_user_query(game)

    row = await shared_read("hltb-catalog", game, lambda: _find_game(game))
    if row is not None and row.hltb_metadata is not None:
        message = _build_message(row.hltb_metadata.hltb_name or row.name, row.hltb_metadata)
        if message is not None:
            if refresh_stale and hltb_refresh_due(
                row.hltb_metadata.synced_at, row.hltb_last_refresh_attempt_at,
            ):
                schedule_hltb_refresh(row.id)
            return message

    message, error = await _store_and_return(game, existing_game=row, allow_create=allow_create)
    if message:
        return message
    return error or "Нет данных по игре"


async def get_hltb_summary(game: str | None) -> str | None:
    """Short summary (stream game-change): overall playtime only."""
    if not game:
        game = await get_current_game()

    if is_non_game_category(game):
        return None

    # `game` always comes from the Twitch category here — an authoritative
    # name, so it is allowed to create the `games` row.
    message = await get_hltb_info(game, allow_create=True, refresh_stale=False)

    summary = message.removeprefix("MrDestructoid ")
    first_block = summary.split(" | ", 1)[0]
    if not first_block.startswith("Прохождение "):
        return None
    return first_block


# --- Добавление игры по ссылке HowLongToBeat (веб-интерфейс) -------------- #

_HLTB_URL_RE = re.compile(r"howlongtobeat\.com/game/(\d+)", re.IGNORECASE)


def parse_hltb_id(value: str) -> int | None:
    """Достаёт id игры из ссылки HLTB или из голого числа.

    Поддерживаются ссылки вида ``https://howlongtobeat.com/game/84121``
    (с любыми параметрами после id) и просто число ``84121``.
    """
    if not value:
        return None
    text = value.strip()
    match = _HLTB_URL_RE.search(text)
    if match:
        return int(match.group(1))
    if text.isdigit():
        return int(text)
    return None


async def _fetch_hltb_entry_by_id(hltb_id: int) -> HowLongToBeatEntry | None:
    """Получает запись HLTB по id (с ретраями, как при поиске по названию).

    Сайт HLTB периодически рвёт соединение при частых запросах, поэтому
    любая ошибка повторяется несколько раз.
    """
    return await shared_read("hltb-id", hltb_id, lambda: _lookup_id(hltb_id))


async def _lookup_id(hltb_id: int) -> HowLongToBeatEntry | None:
    for attempt in range(1, 4):
        try:
            entry = await hltb_workers.lookup(
                "id", str(hltb_id), lambda: HowLongToBeat().search_from_id(hltb_id),
                timeout=HLTB_REQUEST_TIMEOUT_SECONDS,
            )
            if entry is not None:
                return entry
        except TimeoutError:
            return None
        except Exception:  # noqa: BLE001 — сайт бывает капризен к клиенту
            pass
        if attempt < 3:
            await asyncio.sleep(2.0 * attempt)
    return None


async def _find_game_by_hltb_id(session, hltb_id: str) -> Game | None:
    """Игра, у которой в базе уже записан этот hltb_id."""
    game_id = (
        await session.execute(
            select(GameMetadataHLTB.game_id).where(GameMetadataHLTB.hltb_id == hltb_id).limit(1)
        )
    ).scalar_one_or_none()
    if game_id is None:
        return None
    return await session.get(Game, game_id)


def _refresh_conditions(now: datetime, *, recent_release: bool):
    metadata = select(GameMetadataHLTB.game_id).where(GameMetadataHLTB.game_id == Game.id)
    max_age = HLTB_REFRESH_RETRY if recent_release else HLTB_MAX_AGE
    required = (
        select(GameMetadataIGDB.game_id).where(
            GameMetadataIGDB.game_id == Game.id,
            GameMetadataIGDB.release_date <= now,
            GameMetadataIGDB.release_date > now - HLTB_RELEASE_WINDOW,
        ).exists()
        if recent_release else metadata.exists()
    )
    return (
        required,
        ~metadata.where(GameMetadataHLTB.synced_at > now - max_age).exists(),
        or_(
            Game.hltb_last_refresh_attempt_at.is_(None),
            Game.hltb_last_refresh_attempt_at <= now - HLTB_REFRESH_RETRY,
        ),
    )


async def recent_hltb_candidates(limit: int) -> list[int]:
    async with AsyncSessionLocal() as session:
        return list(await session.scalars(
            select(Game.id)
            .where(*_refresh_conditions(utc_now_naive(), recent_release=True))
            .order_by(Game.hltb_last_refresh_attempt_at.asc().nullsfirst(), Game.id)
            .limit(limit)
        ))


def _search_release_hltb(game_name: str) -> HowLongToBeatEntry | None:
    results = HowLongToBeat().search(game_name, similarity_case_sensitive=False)
    if results is None:
        raise ConnectionError("HowLongToBeat search unavailable")
    title = normalize_recommendation_name(game_name)
    matches = {
        entry.game_id: entry for entry in results
        if normalize_recommendation_name(entry.game_name) == title
    }
    return next(iter(matches.values())) if len(matches) == 1 else None


async def refresh_stale_hltb(game_id: int, *, recent_release: bool = False) -> bool | None:
    """Return False on a provider failure, True after a check, or None when not due."""
    attempt = utc_now_naive()
    metadata = GameMetadataHLTB
    try:
        async with AsyncSessionLocal() as session:
            await limit_editor_lock_wait(session)
            game_name = await session.scalar(
                update(Game)
                .where(
                    Game.id == game_id,
                    *_refresh_conditions(attempt, recent_release=recent_release),
                )
                .values(hltb_last_refresh_attempt_at=attempt)
                .returning(Game.name)
            )
            if game_name is None:
                return None
            snapshot = (await session.execute(
                select(metadata.hltb_id, metadata.synced_at).where(metadata.game_id == game_id)
            )).one_or_none()
            await session.commit()

        hltb_id = snapshot.hltb_id if snapshot else None
        async with asyncio.timeout(25):
            provider_id = parse_hltb_id(hltb_id)
            if provider_id is not None:
                if recent_release:
                    entry = await hltb_workers.lookup(
                        "id", str(provider_id), lambda: HowLongToBeat().search_from_id(provider_id),
                        timeout=HLTB_REQUEST_TIMEOUT_SECONDS,
                    )
                else:
                    entry = await _fetch_hltb_entry_by_id(provider_id)
                if entry is None:
                    return not recent_release
                if str(entry.game_id) != str(provider_id):
                    return True
            elif not hltb_id and not is_non_game_category(game_name):
                if recent_release:
                    entry = await hltb_workers.lookup(
                        "release-name", game_name, lambda: _search_release_hltb(game_name),
                        timeout=HLTB_REQUEST_TIMEOUT_SECONDS,
                    )
                else:
                    entry, service_ok = await _search_hltb_with_retries(game_name)
                    if not service_ok:
                        return False
            else:
                return True
        if entry is None:
            return True

        patch = {key: value for key, value in _build_hltb_patch(entry).items() if value is not None}
        patch["synced_at"] = utc_now_naive()
        async with AsyncSessionLocal() as session:
            await limit_editor_lock_wait(session)
            if snapshot is None:
                await session.execute(
                    insert(metadata).values(game_id=game_id, **patch).on_conflict_do_nothing()
                )
            else:
                await session.execute(
                    update(metadata).where(
                        metadata.game_id == game_id,
                        metadata.hltb_id.is_not_distinct_from(snapshot.hltb_id),
                        metadata.synced_at.is_not_distinct_from(snapshot.synced_at),
                    ).values(**patch)
                )
            await session.commit()
        return True
    except (TimeoutError, ConnectionError) as exc:
        logger.warning("HLTB check failed for game %s: %s", game_id, type(exc).__name__)
        return False
    except Exception:
        logger.exception("Could not refresh HLTB for game %s", game_id)
        return False


async def lookup_hltb_by_url(url: str) -> dict | None:
    """Ищет игру по ссылке HLTB.

    Возвращает данные HLTB и подходящую игру из базы (по ``hltb_id`` или по
    названию), либо ``None``, если ссылка не разобрана или игра не найдена.
    """
    hltb_id = parse_hltb_id(url)
    if hltb_id is None:
        return None

    entry = await _fetch_hltb_entry_by_id(hltb_id)
    if entry is None:
        return None

    patch = _build_hltb_patch(entry)
    name = (entry.game_name or "").strip()

    async with AsyncSessionLocal() as session:
        game = await _find_game_by_hltb_id(session, patch["hltb_id"])
        if game is None and name:
            game = await _find_game(name, session=session)
        game_id = int(game.id) if game is not None else None
        game_name = game.name if game is not None else name

    return {
        "hltb_id": patch["hltb_id"],
        "hltb_name": name,
        "all_styles": patch["hltb_all_styles"],
        "main_story": patch["hltb_main_story"],
        "main_extra": patch["hltb_main_extra"],
        "completionist": patch["hltb_completionist"],
        "coop": patch["hltb_coop"],
        "multiplayer": patch["hltb_multiplayer"],
        "review_score": patch["hltb_review_score"],
        "game_id": game_id,
        "game_name": game_name,
        "already_added": game_id is not None,
    }


async def add_hltb_game_by_url(url: str, game_id: int | None = None) -> dict | None:
    """Добавляет игру по ссылке HLTB: сохраняет данные HLTB и обновляет IGDB.

    ``game_id`` — если задан, данные пишутся именно в эту игру (админ выбрал
    её вручную). Иначе игра ищется по ``hltb_id``/названию, а при отсутствии
    создаётся новая.
    """
    hltb_id = parse_hltb_id(url)
    if hltb_id is None:
        return None

    entry = await _fetch_hltb_entry_by_id(hltb_id)
    if entry is None:
        return None

    patch = _build_hltb_patch(entry)
    name = (entry.game_name or "").strip()

    lookup_name = name
    if not lookup_name:
        async with AsyncSessionLocal() as session:
            known = await session.get(Game, game_id) if game_id is not None else None
            known = known or await _find_game_by_hltb_id(session, patch["hltb_id"])
            if known is None:
                return None
            lookup_name = known.name
    igdb_meta = await _fetch_enrichment(lookup_name)
    async with AsyncSessionLocal() as session:
        game: Game | None = None
        if game_id is not None:
            game = await session.get(Game, game_id)
        if game is None:
            game = await _find_game_by_hltb_id(session, patch["hltb_id"])
        if game is None and name:
            game = await _find_game(name, session=session)
        if game is None and name:
            from pipeline.load.load_recommendations import create_game

            game = await create_game(session, name=name)

        if game is None:
            return None

        resolved_id = int(game.id)
        await apply_hltb_patch(session, game_id=resolved_id, patch={
            **patch, "synced_at": utc_now_naive(),
        })
        await _apply_igdb_enrichment(session, resolved_id, igdb_meta)
        await session.commit()

        meta = await session.get(GameMetadataHLTB, resolved_id)

    return {
        "game_id": resolved_id,
        "game_name": game.name,
        "hltb_id": patch["hltb_id"],
        "hltb_name": name,
        "all_styles": meta.hltb_all_styles if meta else None,
    }


async def refresh_hltb_for_game(game_id: int) -> dict | None:
    """Refresh HLTB data using the current link, or the game's name as fallback."""
    async with AsyncSessionLocal() as session:
        game = await session.get(Game, game_id)
        if game is None:
            return None
        current = await session.get(GameMetadataHLTB, game_id)
        current_id = parse_hltb_id(current.hltb_id) if current else None

    entry = await _fetch_hltb_entry_by_id(current_id) if current_id is not None else None
    if entry is None:
        entry, _service_ok = await _search_hltb_with_retries(game.name)
    if entry is None:
        return None

    patch = _build_hltb_patch(entry)
    async with AsyncSessionLocal() as session:
        await limit_editor_lock_wait(session)
        if await session.get(Game, game_id) is None:
            return None
        await apply_hltb_patch(session, game_id=game_id, patch={
            **patch, "synced_at": utc_now_naive(),
        })
        await session.commit()

    return {
        "game_id": game_id,
        "hltb_id": patch["hltb_id"],
        "hltb_name": patch["hltb_name"],
    }
