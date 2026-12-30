"""Match the current channel roster to specific bot grants in one query."""
from sqlalchemy import Text, and_, cast, select

from backend.schemas.vip import VipMember, VipRoster
from database.models import LottoTicket, User, VipOwnership, VipStealPoolEntry, VipStealSettings
from utils.time_utils import utc_now_naive


async def roster(session, channel, viewers):
    owner = VipOwnership
    pool = VipStealPoolEntry
    ticket = LottoTicket
    rows = await session.execute(
        select(owner, pool, ticket)
        .outerjoin(User, User.twitch_user_id == owner.twitch_id)
        .outerjoin(pool, and_(
            owner.source == "pool", owner.reference == cast(pool.id, Text),
            pool.user_id == User.id, pool.revoked_at.is_(None),
            pool.settings_id.in_(select(VipStealSettings.id).join(
                User, User.id == VipStealSettings.streamer_id
            ).where(User.twitch_user_id == channel).correlate(None)),
        ))
        .outerjoin(ticket, and_(
            owner.source == "lotto", owner.reference == cast(ticket.id, Text),
            ticket.twitch_id == owner.twitch_id, ticket.broadcaster_id == channel,
            ticket.vip_status == "active",
        ))
        .where(owner.broadcaster_id == channel)
        .order_by(pool.granted_at, pool.id)
    )
    claims = {claim.twitch_id: (claim, entry, prize) for claim, entry, prize in rows}
    current = {user["user_id"] for user in viewers}
    queue = [uid for uid, (_, entry, _) in claims.items() if entry]
    positions = {uid: i for i, uid in enumerate(queue, 1)}
    members = []
    for user in viewers:
        uid = user["user_id"]
        claim, entry, prize = claims.get(uid, (None, None, None))
        source = "review" if claim else "external"
        granted = expires = None
        if prize:
            source = "lotto"
            granted, expires = prize.vip_requested_at, prize.vip_until
        elif entry:
            source = "pool"
            granted = entry.granted_at
        members.append(VipMember(
            twitch_id=uid, login=user["user_login"], name=user["user_name"],
            source=source, granted_at=granted, expires_at=expires, position=positions.get(uid),
        ))
    missing = sum(1 for uid, (_, entry, prize) in claims.items()
                  if uid not in current and (entry or prize))
    return VipRoster(members=members, checked_at=utc_now_naive(), missing=missing)
