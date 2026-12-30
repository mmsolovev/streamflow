"""Virtual Twitch VIPs scoped to one sandbox process."""
import asyncio
import json
import os
from pathlib import Path
from collections import deque
from functools import partial
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from backend.deps import SessionDep
from backend.routers.lotto import Host, vip_provider
from backend.routers.vip import vip_client
from database.db import AsyncSessionLocal
from database.models import LottoTicket, TwitchReward, TwitchRewardRedemption, User, VipOwnership
from services import lotto_vip, vip_steal_service as pool
from utils.time_utils import utc_now_naive

CHANNEL = "990000002"
PATH = "/api/sandbox/lotto/vip"


class Action(BaseModel):
    user: str
    action: Literal["add", "remove", "buy", "win", "lose", "expire", "uncertain"]


class LocalVip:
    def __init__(self):
        self.roles = set()
        self.path = None
        self.events = deque(maxlen=12)
        self.lock = asyncio.Lock()

    async def restore(self):
        self.path = Path(os.environ["MEDIA_STORAGE_DIR"]).parent / "vip.json"
        if self.path.exists():
            self.roles = set(json.loads(self.path.read_text(encoding="utf8")))
            return
        async with AsyncSessionLocal() as session:
            tickets = (await session.scalars(select(LottoTicket).where(
                LottoTicket.broadcaster_id == "sandbox",
                LottoTicket.vip_status.in_(("active", "manual", "review", "checking", "pending", "removing")),
            ))).all()
            for ticket in tickets:
                if ticket.vip_status in ("active", "manual"):
                    self.roles.add(ticket.twitch_id)
                ticket.broadcaster_id = CHANNEL
                row = await session.get(VipOwnership, ("sandbox", ticket.twitch_id))
                if row:
                    row.broadcaster_id = CHANNEL
            self.save()
            await session.commit()

    def save(self):
        if self.path:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(sorted(self.roles)), encoding="utf8")
            tmp.replace(self.path)

    async def client(self, session):
        return self, CHANNEL

    async def list_vips(self, channel):
        async with AsyncSessionLocal() as session:
            names = await players(session)
        return [{"user_id": uid, "user_login": names.get(uid, uid).lower(),
                 "user_name": names.get(uid, uid)} for uid in sorted(self.roles)]

    async def list_rewards(self, channel):
        return [{"id": "sandbox-vip-" + spec.key, "title": spec.title} for spec in pool.REWARD_SPECS]

    async def update_reward(self, channel, key, **values):
        return {"id": key, **values}

    async def is_vip(self, channel, user):
        return user in self.roles

    async def add_vip(self, channel, user):
        self.roles.add(user)
        self.save()
        self.events.appendleft(f"{user} · VIP выдан")

    async def remove_vip(self, channel, user):
        self.roles.discard(user)
        self.save()
        self.events.appendleft(f"{user} · VIP снят")

    async def timeout(self, channel, moderator, user, seconds):
        self.events.appendleft(f"{user} · Штраф {seconds} с")

    async def update_redemption(self, channel, reward, redemption, status):
        self.events.appendleft("Баллы возвращены" if status == "CANCELED" else "Баллы списаны")


async def players(session):
    tickets = (await session.execute(
        select(LottoTicket.twitch_id, LottoTicket.name).order_by(LottoTicket.id.desc()).limit(500)
    )).all()
    winners = (await session.execute(
        select(LottoTicket.twitch_id, LottoTicket.name).where(LottoTicket.won.is_(True))
        .order_by(LottoTicket.id.desc()).limit(50)
    )).all()
    return dict([*winners, ("demo-a", "PixelFox"), ("demo-b", "AstroCat"), *tickets])


async def redeem(session, api, body):
    now = utc_now_naive()
    settings = await pool.get_or_create_settings(session, 2)
    spec = pool.REWARD_SPECS[0 if body.action in ("buy", "uncertain") else 1]
    reward_id = "sandbox-vip-" + spec.key
    reward = await session.scalar(select(TwitchReward).where(TwitchReward.twitch_reward_id == reward_id))
    if reward is None:
        reward = TwitchReward(streamer_id=2, twitch_reward_id=reward_id, title=spec.title,
                              cost=getattr(settings, spec.cost_attr), is_enabled=True, created_at=now)
        session.add(reward)
    user = await session.scalar(select(User).where(User.twitch_user_id == body.user))
    if user is None:
        user = User(twitch_user_id=body.user)
        session.add(user)
    await session.flush()
    redemption = TwitchRewardRedemption(
        reward_id=reward.id, user_id=user.id, streamer_id=2, twitch_redemption_id=uuid4().hex,
        redeemed_at=now, status="UNFULFILLED",
    )
    session.add(redemption)
    await session.flush()
    attempt = pool.VipStealAttempt(
        settings_id=settings.id, redemption_id=redemption.id, user_id=user.id,
        chance_percent=spec.chance or 100, timeout_seconds=getattr(settings, spec.timeout_attr or "", 0),
        status="processing", queued_at=now, processing_started_at=now,
    )
    session.add(attempt)
    await session.commit()

    class LostReply:
        is_vip = api.is_vip
        update_redemption = api.update_redemption

        async def add_vip(self, channel, viewer):
            await api.add_vip(channel, viewer)
            raise TimeoutError("Ответ потерян после выдачи VIP")

    await pool._process_attempt(session, settings, attempt, LostReply() if body.action == "uncertain" else api,
                                CHANNEL, roll=100 if body.action == "lose" else 1)
    if attempt.error_message:
        api.events.appendleft(f"{body.user} · {attempt.error_message}")


def mount(app):
    api = LocalVip()
    app.state.vip = api
    app.dependency_overrides[vip_client] = lambda: api.client
    grant = partial(lotto_vip.grant, client_factory=api.client)
    app.dependency_overrides[vip_provider] = lambda: grant

    @app.get(PATH)
    async def snapshot(session: SessionDep, host: Host):
        names = await players(session)
        sources = dict((await session.execute(
            select(VipOwnership.twitch_id, VipOwnership.source).where(VipOwnership.broadcaster_id == CHANNEL)
        )).all())
        for user in sorted(api.roles | sources.keys()):
            names.setdefault(user, user)
        return {"players": [{"id": uid, "name": name, "vip": uid in api.roles, "source": sources.get(uid)}
                            for uid, name in names.items()], "events": list(api.events)}

    @app.post(PATH)
    async def simulate(body: Action, session: SessionDep, host: Host):
        async with api.lock:
            if body.user not in await players(session) and body.user not in api.roles:
                raise HTTPException(404, "Зритель не найден")
            if body.action == "add":
                await api.add_vip(CHANNEL, body.user)
            elif body.action == "remove":
                await api.remove_vip(CHANNEL, body.user)
            elif body.action == "expire":
                ticket = await session.scalar(select(LottoTicket).where(
                    LottoTicket.twitch_id == body.user, LottoTicket.vip_status == "active",
                    LottoTicket.broadcaster_id == CHANNEL,
                ).with_for_update())
                if not ticket:
                    raise HTTPException(409, "Нет активного приза лото")
                ticket.vip_next_at = ticket.vip_until = utc_now_naive()
                await session.commit()
                await lotto_vip.expire(session, ticket.id, client_factory=api.client)
            else:
                await redeem(session, api, body)
            return await snapshot(session, host)
