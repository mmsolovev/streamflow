import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.deps import get_current_actor, get_session
from backend.routers.events import router, youtube_id
from services import recap_service
from services.authz_service import Actor, Restrictions, Role


@pytest.mark.parametrize("url", [
    "https://youtu.be/aB_1234-567?t=3",
    "https://www.youtube.com/watch?list=x&v=aB_1234-567",
    "https://m.youtube.com/shorts/aB_1234-567",
])
def test_youtube_id(url):
    assert youtube_id(url) == "aB_1234-567"


@pytest.mark.parametrize("url", [
    "https://youtube.com.example.com/watch?v=aB_1234-567",
    "https://youtu.be/tooShort",
    "https://[",
    "javascript://youtu.be/aB_1234-567",
])
def test_invalid_video(url):
    with pytest.raises(HTTPException) as error:
        youtube_id(url)
    assert error.value.status_code == 422


@pytest.mark.parametrize("role,banned,allowed", [
    (Role.USER, False, False),
    (Role.EDITOR, True, False),
    (Role.EDITOR, False, True),
    (Role.ADMIN, False, True),
])
def test_video_edit(role, banned, allowed):
    app = FastAPI()
    app.include_router(router)
    session = AsyncMock()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_current_actor] = lambda: Actor(
        1, role, Restrictions(service_banned=banned)
    )
    with TestClient(app) as client:
        for url in ("https://youtu.be/aB_1234-567", None):
            response = client.patch("/events/ng2027/video", json={"url": url})
            if allowed:
                assert response.json() == {"youtube_id": "aB_1234-567" if url else None}
            else:
                assert response.status_code == 403
    assert session.commit.await_count == (2 if allowed else 0)


def test_missing_clip_replaced_and_excluded_from_creator_total(monkeypatch):
    candidates = [
        SimpleNamespace(external_id=str(i), creator_user_id=author, views=views)
        for i, (author, views) in enumerate([(1, 100), (2, 60), (1, 40), (2, 30), (3, 10), (3, 5)])
    ]

    async def lookup(resource, ids):
        return {i: dict(title=i, url=i, creator_name=str(candidates[int(i)].creator_user_id))
                for i in ids if i != "0"}

    monkeypatch.setattr(recap_service, "lookup", lookup)
    awards = asyncio.run(recap_service.clip_awards(candidates))
    assert [clip["views"] for clip in awards["clips"]] == [60, 40, 30, 10, 5]
    assert awards["clips"][0]["creator_name"] == "2"
    assert awards["clips"][0]["creator_user_id"] == 2
    assert awards["clipmakers"][0]["name"] == "2"
    assert awards["clipmakers"][0]["views"] == 90


def test_unavailable_twitch_does_not_publish_unchecked_clips(monkeypatch):
    from backend.routers import events

    monkeypatch.setattr(events, "clip_candidates", AsyncMock(return_value=[SimpleNamespace(external_id="x")]))
    monkeypatch.setattr(recap_service, "lookup", AsyncMock(side_effect=TimeoutError))
    with pytest.raises(HTTPException) as error:
        asyncio.run(events.clips(AsyncMock()))
    assert error.value.status_code == 503


def test_avatar_fallback_during_outage(monkeypatch):
    monkeypatch.setattr(recap_service, "lookup", AsyncMock(side_effect=TimeoutError))
    items = [{"twitch_id": "1", "image_url": "saved"}]
    asyncio.run(recap_service.fill_avatars(items))
    assert items[0]["image_url"] == "saved"


def test_top_ten_clips_and_five_verified_creators(monkeypatch):
    candidates = [
        SimpleNamespace(external_id=str(i), creator_user_id=i % 7, views=100 - i)
        for i in range(14)
    ]

    async def lookup(resource, ids):
        return {i: dict(title=i, url=i, creator_name=str(int(i) % 7))
                for i in ids if i != "1"}

    monkeypatch.setattr(recap_service, "lookup", lookup)
    awards = asyncio.run(recap_service.clip_awards(candidates))
    assert [c["title"] for c in awards["clips"]] == ["0", *map(str, range(2, 11))]
    assert [c["name"] for c in awards["clipmakers"]] == list("23456")
