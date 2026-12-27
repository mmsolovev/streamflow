"""Short PostgreSQL transactions around Twitch reads and Telegram writes."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import aliased

from database.models import (
    TelegramAnnouncement as Post,
    TelegramAnnouncementVod as Job,
    TelegramPostEditOperation as Operation,
)
from utils.time_utils import utc_now_naive

LEASE = timedelta(minutes=10)
BLOCKED = ("applying", "needs_review")
REQUESTS = {
    "publish": "publish_now_requested_at",
    "undo": "undo_requested_at",
    "restore": "restore_requested_at",
}
REVIEW = "Результат правки неизвестен. Сверьте пост с журналом вручную. Автоповтор заблокирован."


class LostClaim(Exception):
    """The worker must discard all uncommitted changes."""


def pending(model=Job):
    return or_(*(getattr(model, field).is_not(None) for field in REQUESTS.values()))


def busy(job):
    return getattr(job, "status", None) in BLOCKED or getattr(job, "claim_id", None) is not None or any(
        getattr(job, field, None) is not None for field in REQUESTS.values()
    )


def display_status(job):
    if job.status in BLOCKED:
        return job.status
    return "queued" if busy(job) else job.status


def activity_since(job):
    if job.status in BLOCKED:
        return job.updated_at
    times = [getattr(job, field, None) for field in REQUESTS.values()]
    return next((t for t in times if t), getattr(job, "claimed_at", None))


def post_changed(job, post):
    """Only send an edit against the version observed at request/claim time."""
    since = activity_since(job)
    return bool(since and post.updated_at and post.updated_at > since)


def eligible(*, manual):
    other = aliased(Job)
    conflict = or_(other.claim_id.is_not(None), other.status.in_(BLOCKED))
    if not manual:
        conflict = or_(conflict, pending(other))
    occupied = select(other.id).where(
        other.announcement_id == Job.announcement_id, other.id != Job.id, conflict,
    ).exists()
    return (Job.claim_id.is_(None), Job.status.not_in(BLOCKED),
            pending() if manual else ~pending(), ~occupied)


async def post_available(session, post_id, job_id, *, manual=False):
    if post_id is None:
        return True
    # Serialize decisions for different broadcasts sharing one Telegram message.
    locked = await session.scalar(select(Post.id).where(Post.id == post_id).with_for_update(skip_locked=True))
    if locked is None:
        return False
    conflict = or_(Job.claim_id.is_not(None), Job.status.in_(BLOCKED))
    if not manual:
        conflict = or_(conflict, pending())
    return await session.scalar(select(Job.id).where(
        Job.announcement_id == post_id, Job.id != job_id, conflict,
    ).limit(1)) is None


async def reserve(session, job_id, *, manual=False, scheduled=False):
    statement = select(Job).where(Job.id == job_id, *eligible(manual=manual))
    if not manual:
        statement = statement.where(Job.status.in_(("waiting", "pending_selection")))
    if scheduled:
        statement = statement.where(Job.check_at <= utc_now_naive())
    job = await session.scalar(statement.with_for_update(skip_locked=True))
    if not job or not await post_available(session, job.announcement_id, job.id, manual=manual):
        return None
    commands = [key for key, field in REQUESTS.items() if getattr(job, field)]
    if len(commands) > 1:
        # Legacy versions accepted multiple flags. Never pick one implicitly.
        job.last_error = "Несовместимые команды отменены. Сверьте пост и выберите действие заново."
        job.check_at = None
        job.updated_at = utc_now_naive()
        if job.announcement_id:
            session.add(Operation(
                job_id=job.id, announcement_id=job.announcement_id,
                kind="conflict", status="cancelled", error=", ".join(commands),
                created_at=job.updated_at, requested_by_user_id=job.requested_by_user_id,
            ))
        clear_request(job)
        await session.commit()
        return None
    job.claim_id = uuid4()
    job.claimed_at = utc_now_naive()
    await session.commit()
    return job, commands[0] if commands else None


async def verify(session, job):
    # Check the original identity before allowing any ORM flush after network I/O.
    if job.claim_id is None:
        raise LostClaim
    owner = await session.scalar(select(Job.id).where(
        Job.id == job.id, Job.claim_id == job.claim_id, Job.announcement_id == job.announcement_id,
        Job.status == job.status, Job.check_at.is_not_distinct_from(job.check_at),
    ).with_for_update().execution_options(autoflush=False))
    if owner is None:
        raise LostClaim


def clear_request(job):
    for field in REQUESTS.values():
        setattr(job, field, None)
    job.requested_by_user_id = None


def release(job):
    clear_request(job)
    job.claim_id = job.claimed_at = None


async def abandon(session, job):
    if job.status == "applying":
        job.status = "needs_review"
        job.last_error = REVIEW
        job.updated_at = utc_now_naive()
        await session.execute(update(Operation).where(
            Operation.job_id == job.id, Operation.status == "queued",
        ).values(status="needs_review", error=REVIEW))
    # Before a write the original command/check_at remains durable and retryable.
    job.claim_id = job.claimed_at = None


async def recover(session):
    cutoff = utc_now_naive() - LEASE
    rows = await session.scalars(select(Job).where(
        or_(Job.claim_id.is_not(None), Job.status == "applying"),
        or_(Job.claimed_at.is_(None), Job.claimed_at <= cutoff),
    ).with_for_update(skip_locked=True).limit(50))
    for job in rows:
        await abandon(session, job)
    await session.commit()


async def abort(session, job_id, token):
    await session.rollback()
    current = await session.scalar(select(Job).where(
        Job.id == job_id, Job.claim_id == token,
    ).with_for_update().execution_options(populate_existing=True))
    if current:
        await abandon(session, current)
        await session.commit()


async def complete(session, job, post, operation):
    """Commit the same local state for an acknowledged edit and a verified edit."""
    text, kind = operation.after_text, operation.kind
    now = job.updated_at = utc_now_naive()
    job.last_error = None
    operation.error = None
    operation.applied_at = now
    post.updated_at = now
    if post.media_kind:
        post.caption_snapshot, post.caption_entities_snapshot = text, operation.after_entities
    else:
        post.text_snapshot, post.text_entities_snapshot = text, operation.after_entities
    if kind == "publish":
        operation.status = "applied"
        post.status = job.status = "edited"
        post.edited_text = job.applied_text = text
        job.applied_entities = operation.after_entities
        job.applied_at = now
        job.undone_at = None
    else:
        operation.status = "completed"
        previous = select(Operation.id).where(
            Operation.announcement_id == post.id,
            Operation.kind == "publish",
            Operation.status == "applied",
        )
        if kind == "undo":
            previous = previous.where(Operation.job_id == job.id).order_by(
                Operation.id.desc()
            ).limit(1)
        await session.execute(update(Operation)
                              .where(Operation.id.in_(previous))
                              .values(status="undone"))
        post.edited_text = None
        post.status = "observed"
        job.status = "undone"
        job.undone_at = now
        if kind == "restore":
            job.applied_text = job.applied_entities = None


async def review(session, job, operation_id, outcome, actor_id):
    """Record an operator decision. Never contacts Telegram or enqueues a write."""
    if job.status != "needs_review" or job.claim_id or not job.announcement_id:
        return False
    operation = await session.scalar(select(Operation).where(
        Operation.job_id == job.id, Operation.announcement_id == job.announcement_id,
        Operation.status == "needs_review",
    ).order_by(Operation.id.desc()).limit(1).with_for_update())
    if not operation or operation.id != operation_id or operation.kind not in REQUESTS:
        return False
    post = await session.get(Post, job.announcement_id, with_for_update=True, populate_existing=True)
    if not post or ((post.manually_edited or post.status == "skipped") and outcome != "manual"):
        return False
    job.check_at = None
    job.updated_at = utc_now_naive()
    if outcome == "applied":
        await complete(session, job, post, operation)
    elif outcome == "not_applied":
        operation.status = "failed"
        job.status = "edit_failed" if operation.kind == "publish" else "edited"
        job.last_error = operation.error = "При сверке правка не обнаружена. Автоповтор отключён."
    elif outcome == "manual":
        post.status = "skipped"
        post.manually_edited = True
        post.updated_at = job.updated_at
        job.status = operation.status = "reviewed"
        job.last_error = "Пост оставлен на ручном управлении."
    else:
        raise ValueError("Unknown review outcome")
    release(job)
    session.add(Operation(
        job_id=job.id, announcement_id=job.announcement_id,
        kind="review", status=outcome, requested_by_user_id=actor_id,
        created_at=job.updated_at, applied_at=job.updated_at,
        before_text=operation.before_text, after_text=operation.after_text,
    ))
    return True
