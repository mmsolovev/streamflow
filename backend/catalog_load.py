"""Per-worker admission for game catalog reads and manual upstream refreshes."""
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy.exc import DBAPIError

from backend.config import get_backend_settings


# Only unfinished requests live here. No stored pages or cross-request sessions.
_groups: dict[asyncio.AbstractEventLoop, tuple[asyncio.Semaphore, dict]] = {}
_refreshes: set[int] = set()


async def shared_page(key: tuple, fetch: Callable[[], Awaitable]):
    """Share identical public GETs. Only the owner uses its request's DB session."""
    loop = asyncio.get_running_loop()
    if loop not in _groups:
        slots = asyncio.Semaphore(get_backend_settings().backend_catalog_read_limit)
        _groups[loop] = (slots, {})
    slots, pages = _groups[loop]
    if (pending := pages.get(key)) is not None:
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling() or not pending.cancelled():
                raise
            # Owner disconnected. Elect another reader using its own session.
            return await shared_page(key, fetch)

    pending = pages[key] = loop.create_future()
    try:
        async with slots:
            result = await fetch()
        pending.set_result(result)
        return result
    except asyncio.CancelledError:
        pending.cancel()
        raise
    except Exception as exc:
        pending.set_exception(exc)
        pending.exception()  # Also consume failures when there are no other readers.
        raise
    finally:
        pages.pop(key, None)
        if not pages:
            _groups.pop(loop, None)


@contextmanager
def catalog_write():
    try:
        yield
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) not in {"55P03", "40P01"}:
            raise
        raise HTTPException(409, detail={
            "code": "catalog_write_conflict",
            "message": "Игра занята другим обновлением. Повторите после его завершения.",
        }) from exc


@contextmanager
def manual_refresh(game_id: int):
    """Avoid duplicate writes and unbounded waiting for external services."""
    if game_id in _refreshes:
        raise HTTPException(409, detail={
            "code": "game_refresh_active", "message": "Данные этой игры уже обновляются.",
        })
    if len(_refreshes) >= get_backend_settings().backend_game_refresh_limit:
        raise HTTPException(429, headers={"Retry-After": "5"}, detail={
            "code": "game_refresh_busy", "message": "Уже идут обновления игр. Повторите через несколько секунд.",
        })
    _refreshes.add(game_id)
    try:
        with catalog_write():
            yield
    finally:
        _refreshes.remove(game_id)
