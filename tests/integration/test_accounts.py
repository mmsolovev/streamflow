from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.config import get_backend_settings
from backend.deps import get_current_user
from backend.security.sessions import create_session, hash_secret
from database.models import User, UserProfile, WebSession
from services import twitch_ban_service
from services.user_service import get_or_create_user_by_twitch_id


async def test_login_history_and_current_profile_uniqueness(pg_session):
    ids = []
    for login, display in [("old", "Old"), ("new", "New"), ("new", "Updated")]:
        user = await get_or_create_user_by_twitch_id(
            pg_session, twitch_user_id="901", login=login, display_name=display,
        )
        ids.append(user.id)
        await pg_session.commit()
    assert len(set(ids)) == 1
    rows = await pg_session.execute(
        select(UserProfile.login, UserProfile.display_name, UserProfile.is_current)
        .where(UserProfile.user_id == ids[0]).order_by(UserProfile.id)
    )
    assert rows.all() == [("old", "Old", False), ("new", "Updated", True)]
    pg_session.add(UserProfile(user_id=ids[0], login="another", is_current=True))
    with pytest.raises(IntegrityError) as exc:
        await pg_session.flush()
    assert exc.value.orig.sqlstate == "23505"


@pytest.fixture
async def issued(pg_session, monkeypatch):
    monkeypatch.setattr(twitch_ban_service, "sync_user_twitch_ban", AsyncMock())
    user = User(twitch_user_id="902", profiles=[UserProfile(login="tester")])
    pg_session.add(user)
    await pg_session.flush()
    result = await create_session(pg_session, user.id)
    await pg_session.commit()
    pg_session.expunge_all()
    return result


def request_for(issued, csrf):
    settings = get_backend_settings()
    cookies = f"{settings.backend_cookie_name}={issued.token}; {settings.backend_csrf_cookie_name}={csrf}"
    return Request({"type": "http", "method": "PATCH", "headers": [
        (b"cookie", cookies.encode()), (b"x-csrf-token", csrf.encode()),
    ]})


async def test_authenticated_write_and_csrf_binding(pg_session, issued):
    stored = await pg_session.get(WebSession, issued.web_session.id)
    assert stored.token_hash == hash_secret(issued.token)
    assert stored.csrf_hash == hash_secret(issued.csrf_token)
    with pytest.raises(HTTPException) as rejected:
        await get_current_user(pg_session, request_for(issued, "wrong"))
    assert rejected.value.status_code == 403
    assert rejected.value.detail["code"] == "csrf_failed"
    request = request_for(issued, issued.csrf_token)
    user = await get_current_user(pg_session, request)
    assert user.id == stored.user_id
    assert request.state.current_user is user
    assert stored.expires_at <= stored.absolute_expires_at


@pytest.mark.parametrize("field", ["expires_at", "absolute_expires_at"])
async def test_expired_session_is_deleted(pg_session, issued, field):
    session_id = issued.web_session.id
    stored = await pg_session.get(WebSession, session_id)
    setattr(stored, field, datetime(2000, 1, 1))
    await pg_session.commit()
    with pytest.raises(HTTPException) as rejected:
        await get_current_user(pg_session, request_for(issued, issued.csrf_token))
    assert rejected.value.status_code == 401
    assert await pg_session.get(WebSession, session_id) is None
