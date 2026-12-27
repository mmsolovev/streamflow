from __future__ import annotations

"""
Load layer: writes targeting `users` table (User) and `streamers_on_stream` M2M.
"""

import re
from typing import Iterable

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from database.models import User, UserProfile, Stream, streamers_on_stream
from pipeline.load.load_stream_games import unique_in_order
from services.twitch_service import get_user_display_name
from services.user_service import find_user_by_login, get_or_create_user_by_login


def extract_participants_from_title(title: str | None) -> list[str]:
    title = title or ""
    return unique_in_order([name.lower() for name in re.findall(r"@(\w+)", title)])


def extract_participants_from_titles(titles: Iterable[str | None]) -> list[str]:
    desired_names: list[str] = []
    for title in titles:
        desired_names.extend(extract_participants_from_title(title))
    return unique_in_order(desired_names)


async def sync_stream_participants_from_titles(
    session: AsyncSession,
    stream: Stream,
    titles: Iterable[str | None],
) -> bool:
    """Add title-mentioned participants without removing manual links."""
    desired_names = extract_participants_from_titles(titles)
    if not desired_names:
        return False
    changed = False

    result = await session.execute(
        select(User, UserProfile)
        .join(UserProfile, UserProfile.user_id == User.id)
        .join(streamers_on_stream, streamers_on_stream.c.streamer_id == User.id)
        .where(
            streamers_on_stream.c.stream_id == stream.id,
            UserProfile.is_current.is_(True),
        )
    )
    current_pairs = result.all()
    current_by_login = {
        profile.login.casefold(): (user, profile)
        for user, profile in current_pairs
        if profile.login
    }
    linked_user_ids = {user.id for user, _ in current_pairs}

    for login in desired_names:
        pair = current_by_login.get(login)
        if pair is not None:
            user, profile = pair
        else:
            user = await find_user_by_login(session, login)
            profile = None
            if user is not None:
                profile = await session.scalar(
                    select(UserProfile).where(
                        UserProfile.user_id == user.id,
                        UserProfile.is_current.is_(True),
                    )
                )

        if user is None:
            display_name = await get_user_display_name(login) or login
            user = await get_or_create_user_by_login(session, login, display_name=display_name)
        elif profile is not None and profile.login == login:
            previous_name = profile.display_name
            if not previous_name or previous_name in (login, f"@{login}"):
                display_name = await get_user_display_name(login) or login
                if display_name != previous_name:
                    updated_profile_id = await session.scalar(
                        update(UserProfile)
                        .where(
                            UserProfile.id == profile.id,
                            UserProfile.login == login,
                            UserProfile.is_current.is_(True),
                            UserProfile.display_name == previous_name,
                        )
                        .values(display_name=display_name, updated_at=utc_now_naive())
                        .returning(UserProfile.id)
                    )
                    changed = changed or updated_profile_id is not None

        if user.id in linked_user_ids:
            continue
        added_user_id = await session.scalar(
            pg_insert(streamers_on_stream)
            .values(
                stream_id=stream.id,
                streamer_id=user.id,
                role="guest",
                created_at=utc_now_naive(),
            )
            .on_conflict_do_nothing(
                index_elements=["stream_id", "streamer_id"],
            )
            .returning(streamers_on_stream.c.streamer_id)
        )
        linked_user_ids.add(user.id)
        changed = changed or added_user_id is not None

    return changed


async def sync_stream_participants_from_title(
    session: AsyncSession,
    stream: Stream,
    title: str | None,
) -> bool:
    return await sync_stream_participants_from_titles(session, stream, [title])


__all__ = [
    "extract_participants_from_title",
    "extract_participants_from_titles",
    "get_or_create_user_by_login",
    "sync_stream_participants_from_title",
    "sync_stream_participants_from_titles",
]
