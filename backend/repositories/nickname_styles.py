"""Batch lookup of display styles without exposing account IDs in public tickets."""
import re
from datetime import timedelta

from sqlalchemy import func, select

from database.models import Clip, LottoTicket, NicknameStyle, User, UserProfile
from services.nickname_styles import now


async def lookup(session, keys):
    logins = {key for key in keys if re.fullmatch(r"[a-z0-9_]{1,25}", key)}
    tickets = {int(key[2:]) for key in keys if re.fullmatch(r"t:[0-9]{1,10}", key) and int(key[2:]) <= 2147483647}
    creators = {int(key[2:]) for key in keys if re.fullmatch(r"c:[0-9]{1,9}", key)}
    mapping = {key: key[2:] for key in keys if re.fullmatch(r"i:[0-9]{1,20}", key)}
    if logins:
        name = func.lower(UserProfile.login)
        rows = await session.execute(
            select(name, User.twitch_user_id).join(User, User.id == UserProfile.user_id)
            .where(UserProfile.is_current, name.in_(logins), User.twitch_user_id.is_not(None))
            .order_by(UserProfile.id)
        )
        mapping.update(rows.all())
    if creators:
        rows = await session.execute(select(User.id, User.twitch_user_id).where(
            User.id.in_(creators), User.twitch_user_id.is_not(None),
            select(Clip.id).where(Clip.creator_user_id == User.id, Clip.deleted_at.is_(None)).exists(),
        ))
        mapping.update({f"c:{key}": uid for key, uid in rows})
    if tickets:
        rows = await session.execute(select(LottoTicket.id, LottoTicket.twitch_id).where(LottoTicket.id.in_(tickets)))
        mapping.update({f"t:{ticket}": uid for ticket, uid in rows})
    styles = await session.scalars(select(NicknameStyle).where(NicknameStyle.twitch_id.in_(set(mapping.values()))))
    cache = {row.twitch_id: row for row in styles}
    current = now()
    refresh = set()
    result = {}
    for key, uid in mapping.items():
        row = cache.get(uid)
        due = not row or not row.refresh_at or row.refresh_at <= current
        # Explicit IDs can read already cached paints but cannot start arbitrary
        # external requests. VIP roster ingestion queues its verified IDs.
        if due and not key.startswith("i:"):
            refresh.add(uid)
        result[key] = dict(color=row.color if row else None, paint=row.paint if row else None,
                           pending=due or row.refresh_at <= current + timedelta(minutes=2))
    return result, refresh
