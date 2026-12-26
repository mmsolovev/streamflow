from __future__ import annotations

"""
Load layer: writes targeting `users` table (User) and `streamers_on_stream` M2M.
"""

import re
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from database.models import User, UserProfile, Stream, streamers_on_stream
from pipeline.load.load_stream_games import unique_in_order
from services.user_service import get_or_create_user_by_login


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
        profile.login.casefold(): user
        for user, profile in current_pairs
        if profile.login
    }

    existing_logins = set(current_by_login)
    for name in desired_names:
        if name in existing_logins:
            continue
        user = await get_or_create_user_by_login(session, name)
        await session.execute(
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
        )
        existing_logins.add(name)
        changed = True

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
