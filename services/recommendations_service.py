from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from config.settings import (
    GAMES_SHEET_URL,
    RECOMMENDATIONS_LIMIT,
    RECOMMENDATIONS_STREAMER_LOGIN,
)
from database.db import AsyncSessionLocal
from database.models import Game, GameMetadataIGDB, User, UserProfile, game_recommendations
from services.authz_service import Capability, Role, resolve_actor
from services.games_service import build_game_response, find_game_lookup
from services.media_asset_service import get_game_cover_url
from services.user_service import find_user_by_login
from pipeline.transform.igdb_transform import parse_igdb_score
from pipeline.ingest.igdb_api import (
    fetch_igdb_metadata_by_id,
    fetch_recommendation_metadata,
)
from pipeline.load.load_recommendations import (
    UPCOMING_RELEASE_LOGIN,
    add_recommendation as _db_add_recommendation,
    create_game_with_igdb as _db_create_game_with_igdb,
    find_game_by_query as _db_find_game_by_query,
    find_user_recommendation as _db_find_user_recommendation,
    load_user_recommendations as _db_load_user_recommendations,
    lock_recommender as _db_lock_recommender,
    remove_recommendation as _db_remove_recommendation,
    set_streamer_interested as _db_set_streamer_interested,
)
from pipeline.load.load_games import adopt_game_name as _db_adopt_game_name
from pipeline.transform.recommendations_transform import (
    normalize_recommendation_name as _tx_normalize_recommendation_name,
    normalize_user_login as _tx_normalize_user_login,
)


STATUS_UPCOMING = "upcoming"
STATUS_RELEASED = "released"
STATUS_STREAMED = "streamed"
STATUS_REJECTED = "rejected"
STATUS_NOT_FOUND = "not_found"

ACTIVE_RECOMMENDATION_STATUSES = {STATUS_UPCOMING, STATUS_RELEASED}
ADMIN_DELETE_ALL_MARKERS = {"*", "all", "все"}


@dataclass
class RecommendationSummary:
    id: int
    title: str
    status: str
    release_date: datetime | None
    steam_url: str | None
    igdb_score: float | None
    cover_url: str | None
    recommenders: list[str]
    votes_count: int


@dataclass
class RecommendationActionResult:
    outcome: str
    recommendation: RecommendationSummary | None
    message: str
    accepted: bool = False


class RecommendationLimitExceeded(Exception):
    pass


def _normalize_user_login(value: str) -> str:
    return _tx_normalize_user_login(value)


def _doc_suffix() -> str:
    if GAMES_SHEET_URL:
        return f" | Все в листах РЕЛИЗЫ и СОВЕТЫ: {GAMES_SHEET_URL}"
    return ""


def build_recommendations_help_message() -> str:
    return (
        "MrDestructoid Написать в чат: !рек [точное название игры] — предложить игру для стрима. "
        "Название лучше писать максимально точное"
        + _doc_suffix()
    )


def normalize_recommendation_name(value: str) -> str:
    return _tx_normalize_recommendation_name(value)


async def _get_game_recommenders(session: AsyncSession, game_id: int) -> list[str]:
    result = await session.execute(
        select(UserProfile.login)
        .join(User, User.id == UserProfile.user_id)
        .join(game_recommendations, game_recommendations.c.user_id == User.id)
        .where(
            game_recommendations.c.game_id == game_id,
            UserProfile.is_current.is_(True),
        )
    )
    return [row[0] for row in result.all()]


async def _get_recommenders_count(session: AsyncSession, game_id: int) -> int:
    result = await session.execute(
        select(game_recommendations).where(game_recommendations.c.game_id == game_id)
    )
    return len(result.all())


async def _get_igdb_metadata(session: AsyncSession, game_id: int) -> GameMetadataIGDB | None:
    # Явный запрос вместо game.igdb_metadata: ленивая загрузка relationship
    # в async-сессии падает с MissingGreenlet.
    result = await session.execute(
        select(GameMetadataIGDB).where(GameMetadataIGDB.game_id == game_id)
    )
    return result.scalars().first()


def _as_naive_utc(value: datetime | None) -> datetime | None:
    """Даты в БД хранятся naive UTC — приводим к этому виду перед сравнением."""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


async def build_recommendation_summary(session: AsyncSession, game: Game) -> RecommendationSummary:
    recommenders = await _get_game_recommenders(session, game.id)
    votes_count = await _get_recommenders_count(session, game.id)

    meta = await _get_igdb_metadata(session, game.id)
    release_date = _as_naive_utc(meta.release_date) if meta else None
    steam_url = meta.steam_url if meta else None
    igdb_score = meta.igdb_score if meta else None
    cover_url = await get_game_cover_url(session, int(game.id))

    is_streamed = await _check_if_streamed(session, game.name)

    if is_streamed:
        status = STATUS_STREAMED
    elif release_date and release_date > datetime.now(timezone.utc).replace(tzinfo=None):
        status = STATUS_UPCOMING
    else:
        status = STATUS_RELEASED

    return RecommendationSummary(
        id=game.id,
        title=game.name,
        status=status,
        release_date=release_date,
        steam_url=steam_url,
        igdb_score=igdb_score,
        cover_url=cover_url,
        recommenders=recommenders,
        votes_count=votes_count,
    )


async def _check_if_streamed(session: AsyncSession, game_name: str) -> bool:
    from database.models import StreamGame
    result = await session.execute(
        select(StreamGame)
        .join(Game, Game.id == StreamGame.game_id)
        .where(Game.name == game_name)
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _user_is_privileged(user_login: str) -> bool:
    actor = await resolve_actor(login=user_login)
    return actor.role in {Role.OWNER, Role.STREAMER, Role.ADMIN, Role.EDITOR}


async def _user_is_admin(user_login: str) -> bool:
    actor = await resolve_actor(login=user_login)
    return actor.can_command(Capability.ADMIN_COMMANDS)


async def can_recommend_as_streamer(user_login: str) -> bool:
    return await _user_is_admin(user_login)


async def _user_is_banned(user_login: str) -> bool:
    actor = await resolve_actor(login=user_login)
    if actor.role is not Role.USER or not actor.user_id:
        return False
    from services.twitch_ban_service import sync_user_twitch_ban

    restrictions = await sync_user_twitch_ban(
        actor.user_id,
        actor.twitch_user_id,
        force=False,
    )
    return restrictions.twitch_banned


def _is_streamer_recommendation(user_login: str) -> bool:
    return _normalize_user_login(user_login) == _normalize_user_login(RECOMMENDATIONS_STREAMER_LOGIN)


async def _find_streamed_game_match(query: str):
    return await find_game_lookup(query)


async def _enforce_user_limit(session: AsyncSession, user_login: str) -> str | None:
    if RECOMMENDATIONS_LIMIT <= 0 or await _user_is_privileged(user_login):
        return None
    active_votes = await _db_load_user_recommendations(session, user_login)
    if len(active_votes) < RECOMMENDATIONS_LIMIT:
        return None
    if len(active_votes) > RECOMMENDATIONS_LIMIT:
        raise RecommendationLimitExceeded(
            f"У вас {len(active_votes)} рекомендаций при лимите {RECOMMENDATIONS_LIMIT}. "
            "Снимите лишние рекомендации, чтобы добавить новую."
        )
    oldest = active_votes[0]
    removed_title = oldest.get("name", "")
    await _db_remove_recommendation(session, oldest["user_id"], oldest["game_id"])
    return removed_title


def _format_limit_suffix(removed_title: str | None) -> str:
    if not removed_title:
        return ""
    return f" Самая старая рекомендация «{removed_title}» убрана из списка."


def _make_result(outcome: str, message: str, recommendation: RecommendationSummary | None = None, accepted: bool = False) -> RecommendationActionResult:
    return RecommendationActionResult(outcome=outcome, recommendation=recommendation, message=message, accepted=accepted)


def _make_fake_add_result(query: str) -> RecommendationActionResult:
    return _make_result(
        outcome="created",
        message=f"Игра «{query.strip()}» занесена в таблицу.{_doc_suffix()}",
        accepted=True,
    )


def _make_fake_delete_result(query: str | None = None) -> RecommendationActionResult:
    if query:
        return _make_result(outcome="deleted", message=f"Рекомендация по игре «{query.strip()}» удалена.")
    return _make_result(outcome="deleted", message="Последняя рекомендация удалена.")


def _format_add_message(title: str, removed_title: str | None = None, already_existing: bool = False) -> str:
    prefix = (
        f"Игра «{title}» уже есть в списке, рекомендация добавлена."
        if already_existing
        else f"Игра «{title}» занесена в список рекомендаций."
    )
    return prefix + _format_limit_suffix(removed_title)


async def _vote_for_existing_game(
    session: AsyncSession, game: Game, user_login: str, note: str | None,
) -> RecommendationActionResult:
    duplicate = f"Уже рекомендована «{game.name}»."
    if await _db_find_user_recommendation(session, game.id, user_login):
        return _make_result("duplicate_vote", duplicate)

    try:
        removed_title = await _enforce_user_limit(session, user_login)
    except RecommendationLimitExceeded as exc:
        return _make_result("limit_exceeded", str(exc))
    if not await _db_add_recommendation(session, game, user_login, note=note):
        # Closing the uncommitted session also undoes any quota eviction.
        return _make_result("duplicate_vote", duplicate)
    await session.commit()
    summary = await build_recommendation_summary(session, game)
    return _make_result(
        "voted",
        _format_add_message(summary.title, removed_title=removed_title, already_existing=True),
        recommendation=summary,
        accepted=True,
    )


async def recommend_game(
    query: str,
    user_login: str,
    user_display_name: str,
    igdb_id: str | None = None,
    note: str | None = None,
) -> RecommendationActionResult:
    normalized_query = normalize_recommendation_name(query)
    if not normalized_query:
        return _make_result("invalid", build_recommendations_help_message())

    if await _user_is_banned(user_login):
        return _make_fake_add_result(query)

    streamed_match = await _find_streamed_game_match(query)
    streamer_mode = _is_streamer_recommendation(user_login)
    if streamed_match is not None and not streamer_mode:
        return _make_result("already_streamed", f"Уже была на стримах {await build_game_response(query)}")

    async with AsyncSessionLocal() as session:
        existing = await _db_find_game_by_query(session, query)
        if existing:
            await _db_lock_recommender(session, user_login)
            return await _vote_for_existing_game(session, existing, user_login, note)

    metadata = (
        await fetch_igdb_metadata_by_id(igdb_id)
        if igdb_id
        else await fetch_recommendation_metadata(query)
    )
    if metadata is None:
        return _make_result(
            "not_found",
            f"Не удалось найти игру «{query}». Название лучше писать максимально точное.",
        )

    metadata_streamed_match = await _find_streamed_game_match(metadata.title)
    if metadata_streamed_match is not None and not streamer_mode:
        return _make_result("already_streamed", f"Уже была на стримах {await build_game_response(query)}")

    async with AsyncSessionLocal() as session:
        # Do not hold a row lock while waiting for IGDB.
        await _db_lock_recommender(session, user_login)
        existing = await _db_find_game_by_query(session, metadata.title)
        if existing:
            await _db_adopt_game_name(session, existing, metadata.title, source="igdb")
            return await _vote_for_existing_game(session, existing, user_login, note)

        try:
            removed_title = await _enforce_user_limit(session, user_login)
        except RecommendationLimitExceeded as exc:
            return _make_result("limit_exceeded", str(exc))
        game = await _db_create_game_with_igdb(
            session,
            name=metadata.title,
            igdb_id=metadata.source_game_id,
            release_date=metadata.release_date,
            steam_url=metadata.steam_url,
            igdb_score=parse_igdb_score(metadata.rating_text),
            description_en=metadata.description_short,
            cover_url=metadata.cover_url,
            raw_payload=metadata.source_payload,
        )
        await _db_add_recommendation(session, game, user_login, note=note)

        if _is_streamer_recommendation(user_login):
            await _db_set_streamer_interested(session, game.id, user_login, True)

        await session.commit()
        summary = await build_recommendation_summary(session, game)
        return _make_result(
            "created",
            _format_add_message(summary.title, removed_title=removed_title),
            recommendation=summary,
            accepted=True,
        )


async def delete_own_last_recommendation(user_login: str) -> RecommendationActionResult:
    if await _user_is_banned(user_login):
        return _make_fake_delete_result()

    async with AsyncSessionLocal() as session:
        user = await _get_user(session, user_login)
        if not user:
            return _make_result("not_found", "Нет активных рекомендаций.")

        result = await session.execute(
            select(game_recommendations, Game)
            .join(Game, Game.id == game_recommendations.c.game_id)
            .where(game_recommendations.c.user_id == user.id)
            .order_by(game_recommendations.c.created_at.desc())
            .limit(1)
        )
        row = result.first()
        if not row:
            return _make_result("not_found", "Нет активных рекомендаций.")

        game_name = row.Game.name
        user_id = row.game_recommendations.user_id
        game_id = row.game_recommendations.game_id
        await _db_remove_recommendation(session, user_id, game_id)
        await session.commit()
        return _make_result("deleted", f"Последняя рекомендация по игре «{game_name}» удалена.")


async def delete_own_recommendation_by_title(query: str, user_login: str) -> RecommendationActionResult:
    if not normalize_recommendation_name(query):
        return _make_result("invalid", "Напиши: !рек - [название игры]")

    if await _user_is_banned(user_login):
        return _make_fake_delete_result(query)

    async with AsyncSessionLocal() as session:
        game = await _db_find_game_by_query(session, query)
        if not game:
            return _make_result("not_found", f"Не нашел рекомендацию для «{query}».")

        user_rec = await _db_find_user_recommendation(session, game.id, user_login)
        if not user_rec:
            return _make_result("not_found", f"Не нашел рекомендацию для «{game.name}».")

        await _db_remove_recommendation(session, user_rec["user_id"], user_rec["game_id"])
        await session.commit()
        return _make_result("deleted", f"Рекомендация по игре «{game.name}» удалена.")


async def admin_delete_recommendations(target_user: str, query: str | None, actor_login: str) -> RecommendationActionResult:
    if not await _user_is_admin(actor_login):
        return _make_result("forbidden", "Доступ к команде ограничен.")

    if await _user_is_banned(actor_login):
        return _make_fake_delete_result(query)

    normalized_target = _normalize_user_login(target_user)
    if not normalized_target:
        return _make_result("invalid", "Напиши: !рек -- [ник] [название игры] или !рек -- [ник]")

    async with AsyncSessionLocal() as session:
        if normalized_target in ADMIN_DELETE_ALL_MARKERS:
            if not query:
                return _make_result("invalid", "Для удаления игры целиком напиши: !рек -- * [название игры]")

            game = await _db_find_game_by_query(session, query)
            if not game:
                return _make_result("not_found", f"Игра «{query}» в рекомендациях не найдена.")

            votes_count = await _get_recommenders_count(session, game.id)
            await session.delete(game)
            await session.flush()
            await session.commit()
            return _make_result("deleted", f"Игра «{game.name}» удалена из рекомендаций целиком. Удалено голосов: {votes_count}.")

        if not query:
            user = await _get_user(session, normalized_target)
            if not user:
                return _make_result("not_found", f"У пользователя {target_user} нет активных рекомендаций.")

            votes = await _db_load_user_recommendations(session, normalized_target)
            if not votes:
                return _make_result("not_found", f"У пользователя {target_user} нет активных рекомендаций.")

            removed_titles = []
            for vote in votes:
                removed_titles.append(vote.get("name", ""))
                await _db_remove_recommendation(session, vote["user_id"], vote["game_id"])

            await session.commit()
            return _make_result(
                "deleted",
                f"У пользователя {target_user} удалено рекомендаций: {len(removed_titles)}. Игры: {', '.join(removed_titles[:5])}",
            )

        game = await _db_find_game_by_query(session, query)
        if not game:
            return _make_result("not_found", f"Игра «{query}» в рекомендациях не найдена.")

        user_rec = await _db_find_user_recommendation(session, game.id, normalized_target)
        if not user_rec:
            return _make_result("not_found", f"У пользователя {target_user} нет рекомендации для «{game.name}».")

        await _db_remove_recommendation(session, user_rec["user_id"], user_rec["game_id"])
        await session.commit()
        return _make_result("deleted", f"У пользователя {target_user} удалена рекомендация по игре «{game.name}».")


async def _get_user(session: AsyncSession, login: str) -> User | None:
    if not login:
        return None
    return await find_user_by_login(session, _normalize_user_login(login))


# За сколько дней до/после релиза Twitch-рекомендация считается актуальной.
# До релиза (или если дата неизвестна) — попадает в «Релизы»; если релиз уже
# прошёл более чем за UPCOMING_RELEASE_WINDOW_DAYS дней — рекомендация
# удаляется, а игра остаётся в БД.
UPCOMING_RELEASE_WINDOW_DAYS = 2


async def refresh_recommendation_lifecycle() -> int:
    """Удаляет устаревшие рекомендации псевдопользователя Twitch.

    Twitch-рекомендация перестаёт попадать в «Релизы», когда релиз уже
    состоялся и с него прошло более ``UPCOMING_RELEASE_WINDOW_DAYS`` дней.
    В таком случае сама рекомендация удаляется, но игра в БД остаётся.
    Возвращает число удалённых рекомендаций.
    """
    cutoff = utc_now_naive() - timedelta(days=UPCOMING_RELEASE_WINDOW_DAYS)

    twitch_users = (
        select(User.id)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(UserProfile.login == UPCOMING_RELEASE_LOGIN, UserProfile.is_current.is_(True))
        .scalar_subquery()
    )
    q = (
        select(game_recommendations.c.user_id, game_recommendations.c.game_id)
        .join(GameMetadataIGDB, GameMetadataIGDB.game_id == game_recommendations.c.game_id)
        .where(
            game_recommendations.c.user_id.in_(twitch_users),
            GameMetadataIGDB.release_date.is_not(None),
            GameMetadataIGDB.release_date < cutoff,
        )
    )
    # Игра остаётся в БД — удаляется только строка рекомендации.
    delete_q = delete(game_recommendations).where(
        game_recommendations.c.user_id.in_(twitch_users),
        game_recommendations.c.game_id.in_(
            select(GameMetadataIGDB.game_id).where(
                GameMetadataIGDB.release_date.is_not(None),
                GameMetadataIGDB.release_date < cutoff,
            )
        ),
    )

    async with AsyncSessionLocal() as session:
        stale_count = len((await session.execute(q)).all())
        if not stale_count:
            return 0
        await session.execute(delete_q)
        await session.commit()
        return stale_count
