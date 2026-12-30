"""Transactional VIP reservations. Callers commit together with their own state."""
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import VipOwnership
from services.twitch.vip import TwitchVipApi, TwitchVipError


def rejected(exc: Exception) -> bool:
    """Only explicit rejections rule out an applied mutation."""
    return isinstance(exc, TwitchVipError) and exc.status in (400, 401, 403, 404, 409, 422, 429)


@dataclass(frozen=True)
class Owner:
    source: str
    reference: str | int

    def values(self):
        return dict(source=self.source, reference=str(self.reference))


@dataclass(frozen=True)
class VipAccount:
    broadcaster_id: str
    twitch_id: str

    def _key(self):
        return dict(broadcaster_id=self.broadcaster_id, twitch_id=self.twitch_id)

    async def reserve(self, session: AsyncSession, owner: Owner) -> bool:
        return bool(await session.scalar(
            insert(VipOwnership).values(**self._key(), **owner.values())
            .on_conflict_do_nothing().returning(VipOwnership.source)
        ))

    async def owned_by(self, session: AsyncSession, owner: Owner) -> bool:
        return bool(await session.scalar(
            select(VipOwnership.source).filter_by(**self._key(), **owner.values())
        ))

    async def _verify(self, session: AsyncSession, owner: Owner) -> None:
        # Require a committed reservation. Never hold a DB connection across HTTP.
        async with session.begin():
            if not await self.owned_by(session, owner):
                raise RuntimeError("VIP reservation lost")

    async def grant(self, session: AsyncSession, owner: Owner, api: TwitchVipApi) -> None:
        await self._verify(session, owner)
        await api.add_vip(self.broadcaster_id, self.twitch_id)

    async def revoke(self, session: AsyncSession, owner: Owner, api: TwitchVipApi) -> None:
        await self._verify(session, owner)
        await api.remove_vip(self.broadcaster_id, self.twitch_id)

    async def transfer(self, session: AsyncSession, expected: Owner, new: Owner) -> bool:
        return bool(await session.scalar(
            update(VipOwnership).filter_by(**self._key(), **expected.values())
            .values(**new.values()).returning(VipOwnership.source)
        ))

    async def release(self, session: AsyncSession, expected: Owner) -> bool:
        return bool(await session.scalar(
            delete(VipOwnership).filter_by(**self._key(), **expected.values())
            .returning(VipOwnership.source)
        ))
