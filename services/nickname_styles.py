"""Public name cosmetics. Chat ingestion and rendering never wait on external HTTP."""
import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, or_, update
from sqlalchemy.dialects.postgresql import insert

from database.db import AsyncSessionLocal
from database.models import NicknameStyle as Style
from services import twitch_http, twitch_service
from services.seventv_service import SevenTvApi

logger = logging.getLogger(__name__)
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
IMAGE = re.compile(r"https://cdn\.7tv\.app/paint/[\w-]+/layer/[\w-]+/\dx(?:_static)?\.webp")
PAINT_FRAGMENT = """
fragment PaintStyle on User {
 style { activePaint { data { layers { opacity ty { __typename
 ... on PaintLayerTypeSingleColor { color { hex } }
 ... on PaintLayerTypeLinearGradient { angle repeating stops { at color { hex } } }
 ... on PaintLayerTypeRadialGradient { repeating stops { at color { hex } } }
 ... on PaintLayerTypeImage { images { url scale frameCount } }
 } } shadows { color { hex } offsetX offsetY blur } } } }
}
"""


def now():
    return datetime.now(UTC).replace(tzinfo=None)


async def save_chat_colors(session, events):
    latest = {}
    for event in events:
        uid = event.twitch_user_id
        if not uid or event.chat_color is None or (event.chat_color and not COLOR.fullmatch(event.chat_color)):
            continue
        if uid not in latest or event.created_at >= latest[uid].created_at:
            latest[uid] = event
    if not latest:
        return
    stmt = insert(Style).values([
        dict(twitch_id=uid, color=latest[uid].chat_color or None, color_at=latest[uid].created_at)
        for uid in sorted(latest)
    ])
    await session.execute(stmt.on_conflict_do_update(
        index_elements=["twitch_id"],
        set_={"color": stmt.excluded.color, "color_at": stmt.excluded.color_at},
        where=or_(Style.color_at.is_(None), Style.color_at < stmt.excluded.color_at)
              & Style.color.is_distinct_from(stmt.excluded.color),
    ))


def _hex(obj, opacity=1):
    value = obj["hex"]
    if not re.fullmatch(r"#[\da-fA-F]{6}(?:[\da-fA-F]{2})?", value):
        raise ValueError("Invalid paint color")
    alpha = int(value[7:] or "ff", 16)
    return value[:7] + f"{round(alpha * max(0, min(1, opacity))):02x}"


def paint_style(data):
    """Only emit trusted CSS primitives, never arbitrary markup or URLs."""
    if not data:
        return None
    layers = []
    for layer in data["layers"][:4]:
        ty = layer["ty"]
        kind = ty["__typename"]
        opacity = float(layer["opacity"])
        if kind == "PaintLayerTypeImage":
            images = [img for img in ty["images"] if img["frameCount"] == 1 and IMAGE.fullmatch(img["url"])]
            if images:
                url = min(images, key=lambda img: img["scale"])["url"]
                layers.append(f'url("{url}")')
        elif kind == "PaintLayerTypeSingleColor":
            value = _hex(ty["color"], opacity)
            layers.append(f"linear-gradient({value},{value})")
        elif kind in ("PaintLayerTypeLinearGradient", "PaintLayerTypeRadialGradient"):
            stops = ",".join(
                f'{_hex(stop["color"], opacity)} {float(stop["at"]) * 100:g}%'
                for stop in ty["stops"][:32]
            )
            prefix = "repeating-" if ty["repeating"] else ""
            shape = f'linear-gradient({int(ty["angle"])}deg,' if "angle" in ty else "radial-gradient("
            if stops:
                layers.append(prefix + shape + stops + ")")
    shadows = []
    for shadow in data["shadows"][:2]:
        x, y = (max(-4, min(4, float(shadow[key]))) for key in ("offsetX", "offsetY"))
        blur = min(5, max(0, float(shadow["blur"])))
        shadows.append(f'drop-shadow({x:g}px {y:g}px {blur:g}px {_hex(shadow["color"])})')
    return {"background": ",".join(layers), "shadow": " ".join(shadows)} if layers else None


async def fetch_paints(ids):
    variables = {f"u{i}": uid for i, uid in enumerate(ids)}
    args = ",".join(f"${key}:String!" for key in variables)
    fields = " ".join(f"{key}:userByConnection(platform:TWITCH,platformId:${key}){{...PaintStyle}}"
                      for key in variables)
    data = await SevenTvApi("")._request(f"query Styles({args}){{users{{{fields}}}}}" + PAINT_FRAGMENT, variables)
    result = {}
    for key, uid in variables.items():
        user = data["users"][key]
        paint = user["style"]["activePaint"] if user else None
        result[uid] = paint_style(paint["data"]) if paint else None
    return result


async def fetch_colors(ids):
    token = await twitch_service.get_app_access_token()
    headers = {"Client-ID": twitch_service.CLIENT_ID, "Authorization": f"Bearer {token}"}
    async with twitch_http.client() as client:
        async with client.get("https://api.twitch.tv/helix/chat/color", headers=headers,
                              params=[("user_id", uid) for uid in ids]) as response:
            if response.status == 401:
                twitch_service.invalidate_app_token(token)
            response.raise_for_status()
            data = await response.json()
    return {row["user_id"]: row["color"] or None for row in data["data"]
            if not row["color"] or COLOR.fullmatch(row["color"])}


async def refresh(ids):
    started = now()
    lease = started + timedelta(minutes=2)
    async with AsyncSessionLocal.begin() as session:
        claim = insert(Style).values([dict(twitch_id=uid, refresh_at=lease) for uid in sorted(set(ids))])
        rows = (await session.execute(claim.on_conflict_do_update(
            index_elements=["twitch_id"], set_={"refresh_at": lease},
            where=or_(Style.refresh_at.is_(None), Style.refresh_at <= started),
        ).returning(Style.twitch_id, Style.color_at))).all()
    if not rows:
        return
    targets = [uid for uid, stamp in rows]
    need_color = [uid for uid, stamp in rows if not stamp or started - stamp > timedelta(days=1)]
    paints, colors = {}, {}
    try:
        paints = await fetch_paints(targets)
    except Exception as exc:
        logger.warning("7TV paints unavailable (%s)", type(exc).__name__)
    helix_enabled = bool(twitch_service.CLIENT_ID and twitch_service.CLIENT_SECRET)
    if need_color and helix_enabled:
        try:
            colors = await fetch_colors(need_color)
        except Exception as exc:
            logger.warning("Twitch colors unavailable (%s)", type(exc).__name__)
    async with AsyncSessionLocal.begin() as session:
        for uid in targets:
            complete = uid in paints and (not helix_enabled or uid not in need_color or uid in colors)
            values = {"refresh_at": started + (timedelta(days=1) if complete else timedelta(minutes=30))}
            if uid in paints:
                values["paint"] = paints[uid]
            if uid in colors:
                older = or_(Style.color_at.is_(None), Style.color_at < started)
                values.update(color=case((older, colors[uid]), else_=Style.color),
                              color_at=case((older, started), else_=Style.color_at))
            await session.execute(update(Style).where(
                Style.twitch_id == uid, Style.refresh_at == lease,
            ).values(**values))


class StyleWorker:
    def __init__(self):
        self.pending = {}
        self.wake = asyncio.Event()

    def request(self, ids):
        for uid in ids:
            if len(self.pending) < 2048 and uid and uid.isascii() and uid.isdigit():
                self.pending[uid] = None
        if self.pending:
            self.wake.set()

    async def run(self):
        while True:
            await self.wake.wait()
            await asyncio.sleep(1)
            ids = list(self.pending)[:8]
            for uid in ids:
                self.pending.pop(uid)
            if not self.pending:
                self.wake.clear()
            try:
                await refresh(ids)
            except Exception:
                logger.exception("Nickname style refresh failed")
