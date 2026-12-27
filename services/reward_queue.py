"""Crash recovery shared by the VIP and 7TV reward workers."""
from datetime import datetime, timedelta
import logging

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import SevenTvRedemption, VipStealAttempt

Reward = SevenTvRedemption | VipStealAttempt
STALE_AFTER = timedelta(minutes=10)
logger = logging.getLogger(__name__)


class ClaimLost(RuntimeError):
    """Another worker owns this row now."""


def require_review(row: Reward) -> None:
    row.status = "needs_review"
    row.error_message = "Проверьте результат внешнего действия перед повтором"
    logger.warning("Reward requires review: %s id=%s", row.__tablename__, row.id)


async def claim_reward(
    session: AsyncSession, model: type[Reward], settings_id: int, now: datetime,
) -> Reward | None:
    order = model.queued_at if model is VipStealAttempt else model.redeemed_at
    row = await session.scalar(
        select(model)
        .where(
            model.settings_id == settings_id,
            or_(
                model.status.in_(("queued", "awaiting_fulfillment", "retry_timeout")),
                model.status.in_(("processing", "applying", "confirming_timeout"))
                & (model.processing_started_at <= now - STALE_AFTER),
            ),
        )
        .order_by(order, model.id)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
        .limit(1)
    )
    if row is None:
        return None
    if row.status == "applying":
        # A remote change may have succeeded before the local result was saved.
        require_review(row)
        await session.commit()
        return None
    row.status = "confirming_timeout" if row.status in ("retry_timeout", "confirming_timeout") else "processing"
    row.processing_started_at = now
    await session.commit()
    return row


async def lock_claim(session: AsyncSession, row: Reward) -> bool:
    """Don't resume an old worker after another worker has reclaimed the job."""
    expected = row.status, row.processing_started_at
    await session.refresh(row, with_for_update=True)
    return expected == (row.status, row.processing_started_at)


async def checkpoint(session: AsyncSession, row: Reward, status: str, now: datetime) -> None:
    """Persist progress before the next remote call and lock out competing workers."""
    row.status = status
    row.processing_started_at = now
    await session.commit()
    if not await lock_claim(session, row):
        raise ClaimLost("Reward claim expired")


async def recover_failure(
    session: AsyncSession, model: type[Reward], task_id: int, exc: Exception, *, refund_failed: bool = False,
) -> None:
    """Decide from committed state, including after a lost commit acknowledgement."""
    await session.rollback()
    if isinstance(exc, ClaimLost):
        return
    row = await session.get(model, task_id, with_for_update={"skip_locked": True})
    if row is None or row.status not in ("processing", "applying", "confirming_timeout"):
        return
    if row.status == "applying" and not refund_failed:
        require_review(row)
    else:
        row.status = "retry_timeout" if row.status == "confirming_timeout" else "queued"
        row.error_message = str(exc)[:1000]
    await session.commit()
