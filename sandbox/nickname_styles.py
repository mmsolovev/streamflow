"""Deterministic local styles, including synthetic lotto players."""
from backend.routers.users import style_lookup
from database.models import LottoTicket, UserProfile, User

COLORS = ("#ff8ac6", "#67e8f9", "#a78bfa", "#86efac", "#fbbf24", "#fda4af")


async def demo(session, keys):
    from sqlalchemy import select
    tickets = [int(k[2:]) for k in keys if k.startswith("t:") and k[2:].isdigit() and len(k) <= 12 and int(k[2:]) <= 2147483647]
    names = {f"t:{ticket}": name.lower() for ticket, name in await session.execute(
        select(LottoTicket.id, LottoTicket.name).where(LottoTicket.id.in_(tickets))
    )} if tickets else {}
    creators = [int(k[2:]) for k in keys if k.startswith("c:") and k[2:].isdigit() and len(k) <= 11]
    if creators:
        names.update({f"c:{uid}": login for uid, login in await session.execute(
            select(UserProfile.user_id, UserProfile.login).where(
                UserProfile.user_id.in_(creators), UserProfile.is_current, UserProfile.login.is_not(None),
            )
        )})
    vip_ids = [k[2:] for k in keys if k.startswith("i:")]
    if vip_ids:
        names.update({"i:demo-a": "pixelfox", "i:demo-b": "astrocat"})
        names.update({f"i:{uid}": name.lower() for uid, name in await session.execute(
            select(LottoTicket.twitch_id, LottoTicket.name).where(LottoTicket.twitch_id.in_(vip_ids))
            .order_by(LottoTicket.id)
        )})
        names.update({f"i:{uid}": login.lower() for uid, login in await session.execute(
            select(User.twitch_user_id, UserProfile.login).join(UserProfile, User.id == UserProfile.user_id)
            .where(User.twitch_user_id.in_(vip_ids), UserProfile.is_current, UserProfile.login.is_not(None))
        )})
    styles = {}
    for key in keys:
        name = names.get(key, key)
        n = {"sandboxowner": 2, "sandboxstreamer": 3}.get(name, sum(map(ord, name)) % len(COLORS))
        color = COLORS[n]
        paint = None
        if n % 2 or name in {"sandboxowner", "sandboxstreamer", "бот"}:
            paint = dict(background=f"linear-gradient(105deg,{color},#fff5a5,{COLORS[n-1]})",
                         shadow="drop-shadow(0 1px 1px #0009)")
        styles[key] = dict(color=color, paint=paint)
    return styles, set()


def mount(app):
    app.dependency_overrides[style_lookup] = lambda: demo
