"""Loop-local HTTP connections for Twitch. Credentials belong to individual requests."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import aiohttp

from services.shared_requests import shared_read as shared_read

_TIMEOUT = aiohttp.ClientTimeout(total=10)
_LIMIT = 10
_PER_HOST = 8


@dataclass
class _Pool:
    session: aiohttp.ClientSession
    owners: int = 0


_pools: dict[asyncio.AbstractEventLoop, _Pool] = {}


@asynccontextmanager
async def pool() -> AsyncIterator[None]:
    """Own the transport until the last bot/API lifecycle on this loop exits."""
    loop = asyncio.get_running_loop()
    state = _pools.get(loop)
    if state is None:
        session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=_LIMIT, limit_per_host=_PER_HOST, ttl_dns_cache=60),
            timeout=_TIMEOUT,
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        state = _pools[loop] = _Pool(session)
    state.owners += 1
    try:
        yield
    finally:
        state.owners -= 1
        if not state.owners:
            del _pools[loop]
            await state.session.close()


@asynccontextmanager
async def client() -> AsyncIterator[aiohttp.ClientSession]:
    """Standalone callers, including the pre-start token check, own a short-lived client."""
    state = _pools.get(asyncio.get_running_loop())
    if state is None:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as temporary:
            yield temporary
    else:
        yield state.session
