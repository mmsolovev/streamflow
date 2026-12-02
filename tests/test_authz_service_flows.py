from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from services import authz_service as authz


class FakeResult:
    def __init__(self, *, scalar=None, rows=()):
        self.scalar = scalar
        self.rows = list(rows)

    def scalar_one_or_none(self):
        return self.scalar

    def scalars(self):
        return self

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _statement):
        self.calls += 1
        return next(self.results)


def _user(*, user_id=4, twitch_user_id="123", role="editor", login="viewer"):
    return SimpleNamespace(
        id=user_id,
        twitch_user_id=twitch_user_id,
        role=role,
        current_profile=SimpleNamespace(login=login, display_name=login.title()),
    )


@pytest.mark.asyncio
async def test_resolve_actor_looks_up_by_id_and_loads_active_restrictions(monkeypatch):
    user = _user(role="admin")
    restriction = SimpleNamespace(
        kind="service_ban",
        lifted_at=None,
        expires_at=None,
    )
    db = FakeSession([FakeResult(scalar=user), FakeResult(rows=[restriction])])
    factory = lambda: db
    monkeypatch.setattr(authz, "AsyncSessionLocal", factory)
    monkeypatch.setattr(authz, "_actor_cache", {})

    actor = await authz.resolve_actor(twitch_user_id="123", login="viewer")

    assert actor.role is authz.Role.ADMIN
    assert actor.user_id == 4
    assert actor.restrictions.service_banned
    assert db.calls == 2


@pytest.mark.asyncio
async def test_resolve_actor_falls_back_to_login_then_defaults_unknown_user(monkeypatch):
    user = _user(role="streamer")
    db = FakeSession(
        [FakeResult(scalar=None), FakeResult(scalar=user), FakeResult(rows=[])]
    )
    monkeypatch.setattr(authz, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(authz, "_actor_cache", {})

    actor = await authz.resolve_actor(
        twitch_user_id="missing", login="  VIEWER  ", use_cache=False
    )

    assert actor.role is authz.Role.STREAMER
    assert db.calls == 3

    unknown_db = FakeSession([FakeResult(scalar=None)])
    monkeypatch.setattr(authz, "AsyncSessionLocal", lambda: unknown_db)
    unknown = await authz.resolve_actor(login="guest", use_cache=False)
    assert unknown.user_id is None
    assert unknown.role is authz.Role.USER
    assert unknown.login == "guest"


@pytest.mark.asyncio
async def test_resolve_actor_cache_returns_actor_without_reopening_session(monkeypatch):
    actor = authz.Actor(user_id=8, role=authz.Role.EDITOR)
    cache = {"id:8": (1000.0, actor)}
    monkeypatch.setattr(authz, "_actor_cache", cache)
    monkeypatch.setattr(authz.time, "monotonic", lambda: 10.0)
    monkeypatch.setattr(authz, "AsyncSessionLocal", lambda: pytest.fail("unexpected DB access"))

    assert await authz.resolve_actor(twitch_user_id="8", login="other") is actor


def test_restrictions_ignore_lifted_expired_and_unknown_rows():
    now = datetime(2026, 12, 1)
    restrictions = authz.restrictions_from_rows(
        [
            SimpleNamespace(kind="twitch_ban", lifted_at=None, expires_at=now + timedelta(seconds=1)),
            SimpleNamespace(kind="service_ban", lifted_at=None, expires_at=now),
            SimpleNamespace(kind="service_ban", lifted_at=now, expires_at=None),
            SimpleNamespace(kind="unknown", lifted_at=None, expires_at=None),
        ],
        now=now,
    )

    assert restrictions == authz.Restrictions(twitch_banned=True)


def test_actor_write_properties_and_role_helpers():
    actor = authz.Actor(
        user_id=2,
        role=authz.Role.USER,
        restrictions=authz.Restrictions(twitch_banned=True),
    )
    assert actor.can_write is False
    assert actor.capabilities == ["recommend"]
    assert actor.display_role == "user"
    assert authz.role_at_least("editor", "user")
    assert not authz.role_at_least("user", "admin")
    assert authz.coerce_role("unknown") is authz.Role.USER
    assert authz.display_role(authz.Role.STREAMER) == "admin"
    assert authz.can_any(authz.Role.EDITOR, {authz.Capability.ADMIN_COMMANDS, authz.Capability.EDIT_TABLES})


def test_owner_bootstrap_matches_configured_twitch_identity(monkeypatch):
    monkeypatch.setattr(authz, "OWNER_TWITCH_USER_ID", "77")
    monkeypatch.setattr(authz, "OWNER_TWITCH_LOGIN", "OwnerLogin")
    by_id = SimpleNamespace(twitch_user_id="77", role="user", current_profile=None)
    by_login = SimpleNamespace(twitch_user_id=None, role="editor", current_profile=None)
    other = SimpleNamespace(twitch_user_id="88", role="editor", current_profile=None)

    assert authz.apply_owner_bootstrap(by_id)
    assert by_id.role == authz.Role.OWNER.value
    assert authz.apply_owner_bootstrap(by_login, " ownerlogin ")
    assert not authz.apply_owner_bootstrap(other, "other")
    assert not authz.apply_owner_bootstrap(by_id)
