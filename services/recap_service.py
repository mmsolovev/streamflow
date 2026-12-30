"""Twitch lookups for the annual recap. No changes to the archive."""
import asyncio
import time
from collections import defaultdict

import aiohttp

from config.settings import CLIENT_ID
from services import twitch_http
from services.twitch_service import get_app_access_token, invalidate_app_token

_cache = {}


async def _fetch(resource, ids):
    token = await get_app_access_token()
    async with twitch_http.client() as http:
        async with http.get(
            f"https://api.twitch.tv/helix/{resource}",
            headers={"Client-ID": CLIENT_ID, "Authorization": f"Bearer {token}"},
            params=[("id", item) for item in ids],
            allow_redirects=False,
        ) as response:
            if response.status == 401:
                invalidate_app_token(token)
            if response.status != 200:
                raise RuntimeError(f"Twitch {resource}: HTTP {response.status}")
            rows = (await response.json())["data"]
            return {row["id"]: row for row in rows}


async def lookup(resource, ids):
    result = {}
    now = time.monotonic()
    missing = []
    for item in dict.fromkeys(ids):
        expiry, row = _cache.get((resource, item), (0, None))
        if expiry <= now:
            missing.append(item)
        elif row:
            result[item] = row
    for start in range(0, len(missing), 100):
        batch = tuple(missing[start:start + 100])
        rows = await twitch_http.shared_read(
            "recap-" + resource, batch, lambda: _fetch(resource, batch)
        )
        expiry = time.monotonic() + (300 if resource == "clips" else 3600)
        for item in batch:
            _cache[resource, item] = expiry, rows.get(item)
        result.update(rows)
    return result


LOOKUP_ERRORS = (TimeoutError, aiohttp.ClientError, RuntimeError, KeyError, ValueError, TypeError)


async def fill_avatars(items):
    ids = [item["twitch_id"] for item in items if item["twitch_id"]]
    try:
        async with asyncio.timeout(3):
            users = await lookup("users", ids)
    except LOOKUP_ERRORS:
        return
    for item in items:
        avatar = users.get(item["twitch_id"], {}).get("profile_image_url")
        if avatar:
            item["image_url"] = avatar


async def clip_awards(candidates):
    """Candidates arrive in descending order of archived view counts."""
    top = []
    for start in range(0, len(candidates), 100):
        batch = candidates[start:start + 100]
        live = await lookup("clips", [clip.external_id for clip in batch])
        for clip in batch:
            if row := live.get(clip.external_id):
                top.append(dict(title=row["title"], url=row["url"],
                                creator_name=row.get("creator_name") or None, creator_user_id=clip.creator_user_id,
                                thumbnail_url=row.get("thumbnail_url"), views=clip.views))
                if len(top) == 10:
                    break
        if len(top) == 10:
            break

    # An author's unverified total is an upper bound. Stop when nobody else can reach fifth place.
    authors = defaultdict(list)
    for clip in candidates:
        if clip.creator_user_id:
            authors[clip.creator_user_id].append(clip)
    leaders = []
    totals = sorted(((sum(c.views or 0 for c in clips), uid) for uid, clips in authors.items()),
                    key=lambda pair: (-pair[0], pair[1]))
    for total, uid in totals:
        if len(leaders) == 5 and total < leaders[-1][1]["views"]:
            break
        clips = authors[uid]
        live = await lookup("clips", [c.external_id for c in clips])
        verified = [c for c in clips if c.external_id in live]
        views = sum(c.views or 0 for c in verified)
        if verified:
            creator = live[verified[0].external_id]
            author = dict(name=creator.get("creator_name") or "Зритель", creator_user_id=uid,
                          twitch_id=creator.get("creator_id"),
                          image_url=None, views=views, count=len(verified))
            leaders.append((uid, author))
            leaders.sort(key=lambda pair: (-pair[1]["views"], pair[0]))
            del leaders[5:]
    clipmakers = [author for _, author in leaders]
    if clipmakers:
        await fill_avatars(clipmakers)
    return dict(clips=top, clipmakers=clipmakers)
