"""Потоки user_service на fake-сессии: identity, профили, bulk, enrichment."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError

from services import user_service


class FakeScalars:
    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return self._rows


class FakeResult:
    def __init__(self, *, scalar=None, rows=(), scalars_rows=None):
        self._scalar = scalar
        self._rows = list(rows)
        self._scalars_rows = scalars_rows

    def scalar_one_or_none(self):
        return self._scalar

    def all(self):
        return self._rows

    def scalars(self):
        return FakeScalars(self._scalars_rows if self._scalars_rows is not None else self._rows)


class Nested:
    def __init__(self, session, fail=False):
        self.session = session
        self.fail = fail

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self.fail:
            raise IntegrityError("stmt", {}, Exception("duplicate"))
        return False


class FakeSession:
    def __init__(self, results=(), *, nested_fail=False):
        self.results = iter(results)
        self.nested_fail = nested_fail
        self.added = []
        self.flushes = 0
        self._next_id = 100

    async def execute(self, _stmt):
        return next(self.results)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flushes += 1
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = self._next_id
                self._next_id += 1

    async def commit(self):
        self.commits = getattr(self, "commits", 0) + 1

    def begin_nested(self):
        return Nested(self, fail=self.nested_fail)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


def _chatter(*, name="viewer", display_name=None, user_id=123, broadcaster=False):
    return SimpleNamespace(
        name=name,
        display_name=display_name,
        id=user_id,
        broadcaster=broadcaster,
    )


def _user(*, user_id=1, twitch_user_id="123"):
    return SimpleNamespace(id=user_id, twitch_user_id=twitch_user_id)


def _profile(*, user_id=1, login="viewer", is_current=True):
    return SimpleNamespace(
        user_id=user_id,
        login=login,
        display_name="Viewer",
        is_current=is_current,
        last_seen_at=None,
        updated_at=None,
    )


@pytest.mark.asyncio
async def test_find_user_identity_and_login_lookup():
    user = _user()
    db = FakeSession([FakeResult(scalar=user)])
    assert await user_service._find_user_identity(
        db, twitch_user_id="123", login="viewer"
    ) is user

    db = FakeSession([FakeResult(scalar=None), FakeResult(scalar=user)])
    assert await user_service._find_user_identity(
        db, twitch_user_id="123", login="viewer"
    ) is user

    db = FakeSession([FakeResult(scalar=None), FakeResult(scalar=None)])
    assert await user_service._find_user_identity(
        db, twitch_user_id="123", login="viewer"
    ) is None

    db = FakeSession([FakeResult(scalar=user)])
    assert await user_service.find_user_by_login(db, "viewer") is user


@pytest.mark.asyncio
async def test_ensure_current_profile_same_login_refreshes_in_place():
    user = _user()
    profile = _profile()
    db = FakeSession([FakeResult(scalar=profile)])
    now = datetime(2026, 12, 1)

    result = await user_service._ensure_current_profile(
        db,
        user,
        login="viewer",
        display_name="New",
        now=now,
        twitch_user_id="999",
    )

    assert result is profile
    assert user.twitch_user_id == "123"
    assert profile.display_name == "New"
    assert profile.last_seen_at == now
    assert db.added == []


@pytest.mark.asyncio
async def test_ensure_current_profile_closes_old_and_opens_new():
    user = _user(user_id=4)
    old = _profile(user_id=4, login="old")
    db = FakeSession([FakeResult(scalar=old)])
    now = datetime(2026, 12, 1)

    result = await user_service._ensure_current_profile(
        db,
        user,
        login="new",
        display_name=None,
        now=now,
        twitch_user_id="123",
    )

    assert old.is_current is False
    assert result is db.added[0]
    assert result.login == "new"
    assert result.display_name == "@new"
    assert result.twitch_url == "https://www.twitch.tv/new"
    assert result.first_seen_at == now
    assert result.is_current is True
    assert db.flushes == 1


@pytest.mark.asyncio
async def test_get_or_create_user_updates_existing_and_creates_new(monkeypatch):
    user = _user()
    db = FakeSession([FakeResult(scalar=user), FakeResult(scalar=_profile())])
    existing = await user_service.get_or_create_user(db, _chatter(display_name="Viewer"))

    assert existing is user
    assert db.added == []

    created_db = FakeSession([FakeResult(scalar=None), FakeResult(scalar=None)])
    scheduled = []
    monkeypatch.setattr(
        user_service.asyncio, "create_task", lambda coro: scheduled.append(coro)
    )
    monkeypatch.setattr(
        user_service, "_enrich_user_from_twitch", AsyncMock(return_value=None)
    )

    created = await user_service.get_or_create_user(
        created_db, _chatter(user_id=555, name="newbie", broadcaster=True)
    )

    assert created is created_db.added[0]
    assert created.twitch_user_id == "555"
    assert created.is_streamer is True
    assert created_db.added[1].login == "newbie"
    assert len(scheduled) == 1
    scheduled[0].close()


@pytest.mark.asyncio
async def test_get_or_create_user_integrity_error_falls_back_to_existing():
    user = _user()
    db = FakeSession(
        [FakeResult(scalar=None), FakeResult(scalar=user), FakeResult(scalar=_profile())],
        nested_fail=True,
    )
    result = await user_service.get_or_create_user(
        db, _chatter(user_id=None, name="legacy")
    )

    assert result is user


@pytest.mark.asyncio
async def test_get_or_create_user_integrity_error_reraises_when_missing():
    db = FakeSession(
        [FakeResult(scalar=None), FakeResult(scalar=None), FakeResult(scalar=None), FakeResult(scalar=None)],
        nested_fail=True,
    )
    with pytest.raises(IntegrityError):
        await user_service.get_or_create_user(db, _chatter())


@pytest.mark.asyncio
async def test_get_or_create_user_by_twitch_id_existing_and_new():
    user = _user()
    db = FakeSession([FakeResult(scalar=user), FakeResult(scalar=_profile())])
    assert await user_service.get_or_create_user_by_twitch_id(
        db, twitch_user_id="123", login="viewer", display_name="Viewer"
    ) is user

    db = FakeSession([FakeResult(scalar=None), FakeResult(scalar=None)])
    created = await user_service.get_or_create_user_by_twitch_id(
        db, twitch_user_id="777", login="new", display_name=None
    )
    assert created.twitch_user_id == "777"
    assert db.added[1].display_name == "@new"


@pytest.mark.asyncio
async def test_get_or_create_user_by_twitch_id_integrity_fallback():
    user = _user()
    db = FakeSession(
        [
            FakeResult(scalar=None),
            FakeResult(scalar=None),
            FakeResult(scalar=user),
            FakeResult(scalar=_profile()),
        ],
        nested_fail=True,
    )
    assert await user_service.get_or_create_user_by_twitch_id(
        db, twitch_user_id="123", login="viewer", display_name="Viewer"
    ) is user


@pytest.mark.asyncio
async def test_get_or_create_user_by_login_existing_and_new():
    user = _user()
    db = FakeSession([FakeResult(scalar=user)])
    assert await user_service.get_or_create_user_by_login(db, "viewer") is user

    db = FakeSession([FakeResult(scalar=None)])
    created = await user_service.get_or_create_user_by_login(db, "new")
    assert created.id is not None
    assert db.added[1].login == "new"


@pytest.mark.asyncio
async def test_users_bulk_resolves_profiles_and_renames_current(monkeypatch):
    existing = _user(user_id=3, twitch_user_id="123")
    profile = _profile(user_id=3, login="old")
    db = FakeSession(
        [
            FakeResult(scalars_rows=[existing]),
            FakeResult(rows=[("old", existing)]),
            FakeResult(scalars_rows=[profile]),
        ]
    )

    result = await user_service.get_or_create_users_bulk(
        db, [("123", "new", "New Name")]
    )

    assert result["123"] is existing
    assert profile.is_current is False
    assert db.added[0].login == "new"
    assert db.added[0].display_name == "New Name"


@pytest.mark.asyncio
async def test_enrich_user_returns_early_without_credentials(monkeypatch):
    monkeypatch.setattr(user_service.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(user_service, "CLIENT_ID", None)
    monkeypatch.setattr(user_service, "TWITCH_ACCESS_TOKEN", None)

    await user_service._enrich_user_from_twitch("123")


@pytest.mark.asyncio
async def test_enrich_user_skips_non_200_and_empty_payload(monkeypatch):
    monkeypatch.setattr(user_service.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(user_service, "CLIENT_ID", "client")
    monkeypatch.setattr(user_service, "TWITCH_ACCESS_TOKEN", "token")

    class Response:
        def __init__(self, status, payload=None):
            self.status = status
            self._payload = payload or {}

        async def json(self):
            return self._payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    class Http:
        def __init__(self, response):
            self.response = response

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        def get(self, *_args, **_kwargs):
            return self.response

    monkeypatch.setattr(
        user_service.aiohttp,
        "ClientSession",
        lambda: Http(Response(500)),
    )
    await user_service._enrich_user_from_twitch("123")

    monkeypatch.setattr(
        user_service.aiohttp,
        "ClientSession",
        lambda: Http(Response(200, {"data": []})),
    )
    await user_service._enrich_user_from_twitch("123")


@pytest.mark.asyncio
async def test_enrich_user_updates_profile_and_commits(monkeypatch):
    monkeypatch.setattr(user_service.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(user_service, "CLIENT_ID", "client")
    monkeypatch.setattr(user_service, "TWITCH_ACCESS_TOKEN", "token")

    class Response:
        status = 200

        async def json(self):
            return {
                "data": [
                    {
                        "id": "123",
                        "login": "viewer",
                        "display_name": "Viewer",
                        "profile_image_url": "http://img",
                    }
                ]
            }

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    class Http:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        def get(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr(user_service.aiohttp, "ClientSession", lambda: Http())

    user = _user()
    profile = _profile()
    db = FakeSession(
        [FakeResult(scalar=user), FakeResult(scalar=profile), FakeResult(scalar=profile)]
    )

    class DB:
        def __call__(self):
            return db

    monkeypatch.setattr("database.db.AsyncSessionLocal", DB())

    await user_service._enrich_user_from_twitch("123")

    assert profile.profile_image_url == "http://img"
    assert db.commits == 1
