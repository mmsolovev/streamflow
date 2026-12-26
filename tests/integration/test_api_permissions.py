"""Exercise the ASGI app, including cookie auth, CSRF and committed service writes."""
import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select

from backend.app import create_app
from backend.config import get_backend_settings
from backend.routers import auth as auth_router
from backend.security.sessions import create_session
from config import settings
from database.models import (
    Game, ModerationAudit, Stream, User, UserProfile, UserRestriction, WebSession,
    game_recommendations, streamer_games,
)
from pipeline.load.load_recommendations import create_game
from services import authz_service, recommendations_service as rec, streamer_service, twitch_ban_service
from services.twitch_ban_service import sync_user_twitch_ban as real_ban_sync


@pytest.fixture
async def api(pg_sessions, monkeypatch):
    monkeypatch.setattr(authz_service, "OWNER_TWITCH_LOGIN", "")
    monkeypatch.setattr(authz_service, "OWNER_TWITCH_USER_ID", "")
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    monkeypatch.setattr(rec, "RECOMMENDATIONS_STREAMER_LOGIN", "channel")
    monkeypatch.setattr(rec, "RECOMMENDATIONS_LIMIT", 5)
    monkeypatch.setattr(twitch_ban_service, "sync_user_twitch_ban",
                        AsyncMock(return_value=authz_service.Restrictions()))
    for name in ("fetch_igdb_metadata_by_id", "fetch_recommendation_metadata"):
        monkeypatch.setattr(rec, name, AsyncMock(side_effect=AssertionError("Unexpected IGDB call")))
    async with pg_sessions() as db:
        channel = User(twitch_user_id="9001", role="streamer", profiles=[UserProfile(login="channel")])
        game = await create_game(db, "Celeste")
        db.add(channel)
        await db.commit()
    monkeypatch.setattr(streamer_service, "_cache", None)
    monkeypatch.setattr(streamer_service, "_pick_override", lambda: channel.id)
    # ASGITransport does not start the application maintenance loop.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
    ) as client:
        yield client, game.id, channel.id


async def account(sessions, role="user", *, login="viewer", ban=None):
    async with sessions() as db:
        user = User(twitch_user_id={"viewer": "9002", "target": "9003", "second_editor": "9004"}[login],
                    role=role, profiles=[UserProfile(login=login, display_name=login)])
        db.add(user)
        await db.flush()
        if ban:
            db.add(UserRestriction(user_id=user.id, kind=ban, created_at=datetime(2025, 1, 1),
                                   source="manual" if ban == "service_ban" else "twitch_api"))
        issued = await create_session(db, user.id)
        await db.commit()
        return user.id, issued


def headers(issued, csrf=None):
    settings = get_backend_settings()
    token = csrf or issued.csrf_token
    return {
        "Cookie": f"{settings.backend_cookie_name}={issued.token}; {settings.backend_csrf_cookie_name}={token}",
        "X-CSRF-Token": token,
    }


def check(response, status, code=None):
    assert response.status_code == status, response.text
    if code:
        assert response.json()["detail"]["code"] == code


async def test_parallel_web_requests_share_ban_refresh_without_pool_starvation(api, pg_sessions, monkeypatch):
    client, _, _ = api
    user_id, editor = await account(pg_sessions, "editor")
    auth = headers(editor)
    arrived = 0
    ready = asyncio.Event()

    async def sync(*args):
        nonlocal arrived
        arrived += 1
        if arrived == 20:
            ready.set()
        return await real_ban_sync(*args)

    async def helix(twitch_id):
        assert twitch_id == "9002"
        await asyncio.wait_for(ready.wait(), timeout=10)
        assert pg_sessions.kw["bind"].sync_engine.pool.checkedout() == 0
        return False

    check_ban = AsyncMock(side_effect=helix)
    monkeypatch.setattr(twitch_ban_service, "sync_user_twitch_ban", sync)
    monkeypatch.setattr(twitch_ban_service, "check_twitch_ban", check_ban)
    monkeypatch.setattr(twitch_ban_service, "_last_checked", {})
    monkeypatch.setattr(twitch_ban_service, "TWITCH_BAN_CHECK_TTL_SECONDS", 60)
    responses = await asyncio.gather(*(client.get("auth/me", headers=auth) for _ in range(20)))
    for response in responses:
        check(response, 200)
    assert user_id in twitch_ban_service._last_checked
    check(await client.get("auth/me", headers=auth), 200)
    assert arrived == 20
    check_ban.assert_awaited_once()


async def test_concurrent_refresh_releases_connection_and_rejects_duplicate(api, pg_sessions, monkeypatch):
    client, game_id, _ = api
    monkeypatch.setattr(get_backend_settings(), "backend_game_refresh_limit", 1)
    async with pg_sessions() as db:
        other = await create_game(db, "Other")
        await db.commit()
    _, editor = await account(pg_sessions, role="editor")
    entered, release = asyncio.Event(), asyncio.Event()

    async def refresh(key):
        assert key == game_id
        assert pg_sessions.kw["bind"].sync_engine.pool.checkedout() == 0
        entered.set()
        await release.wait()
        return {"game_id": key, "hltb_id": "42", "hltb_name": "Celeste"}

    monkeypatch.setattr("services.hltb_service.refresh_hltb_for_game", refresh)
    url = f"games/{game_id}/refresh-hltb"
    first = asyncio.create_task(client.post(url, headers=headers(editor)))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        check(await client.post(url, headers=headers(editor)), 409, "game_refresh_active")
        busy = await client.post(f"games/{other.id}/refresh-hltb", headers=headers(editor))
        check(busy, 429, "game_refresh_busy")
        assert busy.headers["Retry-After"] == "5"
        check(await client.get("games"), 200)
    finally:
        release.set()
        check(await first, 200)


async def test_game_tags_remain_readable_during_conflicting_import(api, pg_sessions):
    client, game_id, _ = api
    _, editor = await account(pg_sessions, role="editor")
    url = f"games/{game_id}/tags"
    body = {"genres": ["Adventure"]}
    async with pg_sessions() as loader:
        await loader.get(Game, game_id, with_for_update=True)
        response = await client.patch(url, headers=headers(editor), json=body)
        check(response, 409, "catalog_write_conflict")
        assert (await client.get(url)).json()["genres"] == []
        await loader.rollback()
    check(await client.patch(url, headers=headers(editor), json=body), 200)
    assert (await client.get(url)).json()["genres"] == ["Adventure"]


async def test_stream_tag_decisions(api, pg_sessions):
    client, *_ = api
    async with pg_sessions() as db:
        stream = Stream(external_id="test-tags")
        db.add(stream)
        await db.commit()
        url = f"streams/{stream.id}/tags"
    _, viewer = await account(pg_sessions)
    _, editor = await account(pg_sessions, role="editor", login="target")
    body = {"tags": ["Pinned"], "expected_tags": []}
    check(await client.patch(url, json=body, headers=headers(viewer)), 403)
    check(await client.patch(url, json=body, headers=headers(editor, "bad")), 403)
    auth = headers(editor)
    response = await client.patch(url, json=body, headers=auth)
    check(response, 200)
    assert response.json()["overrides"] == [{"name": "Pinned", "decision": "include"}]
    check(await client.patch(url, json=body, headers=auth), 409, "stream_tags_changed")
    response = await client.patch(url, json={"tags": ["Pinned"], "reset_tags": ["Pinned"]}, headers=auth)
    check(response, 200)
    assert response.json()["tags"] == []
    assert (await client.get(url)).json()["overrides"] == []


async def votes(sessions):
    async with sessions() as db:
        return (await db.execute(select(
            game_recommendations.c.user_id, game_recommendations.c.game_id,
            game_recommendations.c.recommendation_note,
        ).order_by(game_recommendations.c.user_id))).all()


@pytest.mark.parametrize("role,ban,can_vote,can_edit", [
    ("user", None, True, False),
    ("editor", None, True, True),
    ("admin", None, True, True),
    ("streamer", None, True, True),
    ("owner", None, True, True),
    ("user", "service_ban", False, False),
    ("editor", "service_ban", False, False),
    ("admin", "service_ban", False, False),
    ("streamer", "service_ban", False, False),
    ("owner", "service_ban", True, True),
    ("user", "twitch_ban", False, False),
    ("editor", "twitch_ban", True, True),
])
async def test_web_writes(api, pg_sessions, role, ban, can_vote, can_edit):
    client, game_id, streamer_id = api
    uid, issued = await account(pg_sessions, role, ban=ban)
    auth = headers(issued)
    me = await client.get("auth/me", headers=auth)
    check(me, 200)
    assert me.json()["can_write"] is (can_vote or can_edit)
    result = await client.patch(f"games/{game_id}/streamer-state", headers=auth,
                                json={"liked": True, "completed": False})
    check(result, 200 if can_edit else 403)
    async with pg_sessions() as db:
        rows = await db.execute(select(streamer_games.c.streamer_id, streamer_games.c.game_id,
                                       streamer_games.c.liked, streamer_games.c.completed))
        assert rows.all() == ([(streamer_id, game_id, True, False)] if can_edit else [])

    result = await client.post("recommendations", headers=auth, json={"query": "Celeste", "note": "play"})
    check(result, 200 if can_vote else 403)
    assert await votes(pg_sessions) == ([(uid, game_id, "play")] if can_vote else [])
    if not can_vote:
        async with pg_sessions() as db:
            await db.execute(game_recommendations.insert().values(user_id=uid, game_id=game_id))
            await db.commit()
    check(await client.delete(f"recommendations/{game_id}", headers=auth), 200 if can_vote else 403)
    assert await votes(pg_sessions) == ([] if can_vote else [(uid, game_id, None)])


async def test_cookie_and_csrf_binding(api, pg_sessions):
    client, game_id, _ = api
    uid, issued = await account(pg_sessions, "editor")
    async with pg_sessions() as db:
        newer = await create_session(db, uid)
        await db.commit()
    valid = headers(newer)
    check(await client.post("auth/logout", headers=headers(issued)), 204)
    check(await client.get("auth/me", headers=valid), 200)
    for auth, status, code in [
        ({}, 401, "unauthorized"),
        (headers(issued), 401, "unauthorized"),
        ({"Cookie": valid["Cookie"]}, 403, "csrf_failed"),
        ({"Cookie": valid["Cookie"].split(";")[0], "X-CSRF-Token": newer.csrf_token}, 403, "csrf_failed"),
        ({**valid, "X-CSRF-Token": "wrong"}, 403, "csrf_failed"),
        (headers(newer, issued.csrf_token), 403, "csrf_failed"),
    ]:
        response = await client.patch(f"games/{game_id}/streamer-state", headers=auth,
                                      json={"liked": True, "completed": True})
        check(response, status, code)
        async with pg_sessions() as db:
            assert await db.scalar(select(streamer_games.c.game_id)) is None


@pytest.mark.parametrize("actor,old,new,banned,status", [
    ("user", "user", "editor", False, 403),
    ("editor", "user", "editor", False, 403),
    ("admin", "user", "editor", False, 200),
    ("streamer", "editor", "user", False, 200),
    ("owner", "user", "editor", False, 200),
    ("admin", "user", "admin", False, 403),
    ("streamer", "editor", "streamer", False, 403),
    ("admin", "streamer", "user", False, 403),
    ("streamer", "admin", "editor", False, 403),
    ("owner", "user", "admin", False, 200),
    ("owner", "admin", "streamer", False, 200),
    ("owner", "streamer", "user", False, 200),
    ("admin", "user", "editor", True, 403),
    ("streamer", "editor", "user", True, 403),
    ("owner", "owner", "admin", False, 403),
    ("owner", "user", "owner", False, 422),
    ("admin", "editor", "editor", False, 200),
])
async def test_manage_roles(api, pg_sessions, actor, old, new, banned, status):
    client, _, _ = api
    actor_id, issued = await account(pg_sessions, actor, ban="service_ban" if banned else None)
    target_id, target = await account(pg_sessions, old, login="target")
    async with pg_sessions() as db:
        second = await create_session(db, target_id)
        await db.commit()
    result = await client.patch(f"admin/users/{target_id}/role", headers=headers(issued),
                                json={"role": new, "reason": "test"})
    check(result, status, "service_banned" if banned else None)
    changed = status == 200 and old != new
    async with pg_sessions() as db:
        assert (await db.get(User, target_id)).role == (new if changed else old)
        audit = await db.execute(select(
            ModerationAudit.actor_user_id, ModerationAudit.target_user_id, ModerationAudit.action,
            ModerationAudit.old_value, ModerationAudit.new_value, ModerationAudit.reason,
        ))
        assert audit.all() == ([(actor_id, target_id, "role_changed", old, new, "test")] if changed else [])
        sessions = await db.scalars(select(WebSession.id).where(WebSession.user_id == target_id))
        assert set(sessions) == (set() if changed else {target.web_session.id, second.web_session.id})
    check(await client.get("auth/me", headers=headers(target)), 401 if changed else 200)


async def test_management_lists_permissions_and_filters_users_by_role(api, pg_sessions):
    client, _, _ = api
    _, admin = await account(pg_sessions, "admin")
    target_id, editor = await account(pg_sessions, "editor", login="target")
    owner_id, owner = await account(pg_sessions, "owner", login="second_editor")
    auth = headers(admin)

    check(await client.get("admin/roles"), 401)
    check(await client.get("admin/roles", headers=headers(editor)), 403, "forbidden")
    catalog = await client.get("admin/roles", headers=auth)
    check(catalog, 200)
    assert {entry["role"]: set(entry["capabilities"]) for entry in catalog.json()} == {
        role.value: {cap.value for cap in grants}
        for role, grants in authz_service.ROLE_CAPABILITIES.items()
    }

    listing = await client.get("admin/users", params={"q": "TAR", "role": "editor"}, headers=auth)
    check(listing, 200)
    assert listing.json()["total"] == 1
    [record] = listing.json()["items"]
    assert (record["id"], record["assignable_roles"]) == (target_id, ["user"])
    listing = await client.get("admin/users", params={"q": "TAR", "role": "user"}, headers=auth)
    check(listing, 200)
    assert listing.json()["total"] == 0

    listing = await client.get("admin/users", headers=headers(owner))
    check(listing, 200)
    options = {row["id"]: row["assignable_roles"] for row in listing.json()["items"]}
    assert options[owner_id] == []
    assert options[target_id] == ["streamer", "admin", "user"]


async def test_concurrent_role_change_rejects_stale_edit(api, pg_sessions):
    client, _, _ = api
    _, owner = await account(pg_sessions, "owner")
    target_id, _ = await account(pg_sessions, "user", login="target")
    url = f"admin/users/{target_id}/role"
    results = await asyncio.gather(*(
        client.patch(url, headers=headers(owner), json={"role": role, "expected_role": "user"})
        for role in ("editor", "admin")
    ))
    successful, conflict = sorted(results, key=lambda result: result.status_code)
    check(successful, 200)
    check(conflict, 409, "role_changed")
    async with pg_sessions() as db:
        assert (await db.get(User, target_id)).role == successful.json()["role"]
        assert await db.scalar(select(func.count(ModerationAudit.id))) == 1


async def test_project_write_policy_keeps_reads_and_rejects_changes(api, pg_sessions, monkeypatch):
    client, game_id, _ = api
    user_id, issued = await account(pg_sessions, "editor", login="target")
    _, owner = await account(pg_sessions, "owner")
    auth = headers(issued)
    before = await client.get("auth/me", headers=auth)
    check(before, 200)
    monkeypatch.setattr(settings, "PROJECT_READ_ONLY_TWITCH_IDS", frozenset({"9003"}))
    monkeypatch.setattr(
        "backend.routers.hltb.lookup_hltb_by_url",
        AsyncMock(return_value={"hltb_id": "42", "hltb_name": "Celeste"}),
    )
    recommendation = AsyncMock()
    monkeypatch.setattr(rec, "recommend_game", recommendation)

    assert (await client.get("auth/me", headers=auth)).json() == before.json()
    check(await client.get("games", headers=auth), 200)
    check(await client.post("hltb/lookup", headers=auth, json={"url": "42"}), 200)
    check(await client.post("recommendations", headers=auth, json={"query": "Celeste"}), 403, "error")
    check(await client.patch(f"games/{game_id}/streamer-state", headers=auth,
                             json={"liked": True, "completed": False}), 403, "error")
    check(await client.patch(f"admin/users/{user_id}/role", headers=headers(owner),
                             json={"role": "admin"}), 403, "error")
    recommendation.assert_not_awaited()
    async with pg_sessions() as db:
        assert await db.scalar(select(streamer_games.c.game_id)) is None
        assert (await db.get(User, user_id)).role == "editor"
        assert await db.scalar(select(ModerationAudit.id)) is None
    check(await client.post("auth/logout", headers=auth), 204)
    check(await client.get("auth/me", headers=auth), 401)
    check(await client.patch(f"admin/users/{user_id}/role", headers=headers(owner),
                             json={"role": "user"}), 200)


async def test_project_write_policy_keeps_normal_oauth_login(api, monkeypatch):
    client, _, _ = api
    monkeypatch.setattr(settings, "PROJECT_READ_ONLY_TWITCH_IDS", frozenset({"9001"}))
    monkeypatch.setattr(get_backend_settings(), "backend_frontend_url", None)
    monkeypatch.setattr(auth_router, "exchange_code", AsyncMock(return_value={"access_token": "test"}))
    monkeypatch.setattr(auth_router, "fetch_twitch_user", AsyncMock(return_value={
        "id": "9001", "login": "channel", "display_name": "Channel",
    }))
    store_login = AsyncMock()
    store_streamer = AsyncMock()
    monkeypatch.setattr(auth_router, "_store_login_authorization", store_login)
    monkeypatch.setattr(auth_router, "_store_streamer_authorization", store_streamer)

    for flow, expected in (("login", 200), ("streamer", 403)):
        state = f"{flow}.test"
        cookie = f"{get_backend_settings().backend_oauth_state_cookie_name}={state}"
        response = await client.get("auth/callback", params={"code": "test", "state": state},
                                    headers={"Cookie": cookie})
        check(response, expected, "error" if expected == 403 else None)
        if expected == 200:
            assert get_backend_settings().backend_cookie_name in response.cookies
    store_login.assert_awaited_once()
    store_streamer.assert_not_awaited()


@pytest.mark.parametrize("actor,target_role", [
    ("user", "user"), ("editor", "user"), ("admin", "user"), ("streamer", "user"),
    ("owner", "owner"), ("owner", "admin"),
])
async def test_manage_service_ban(api, pg_sessions, actor, target_role):
    client, _, _ = api
    actor_id, issued = await account(pg_sessions, actor)
    target_id, target = await account(pg_sessions, target_role, login="target")
    path = f"admin/users/{target_id}/restrictions"
    auth = headers(issued)
    result = await client.post(path, headers=auth, json={"reason": "test"})
    if actor != "owner" or target_role == "owner":
        check(result, 403, "owner_protected" if target_role == "owner" else "forbidden")
        async with pg_sessions() as db:
            assert await db.scalar(select(UserRestriction.id)) is None
            assert await db.scalar(select(ModerationAudit.id)) is None
            assert await db.get(WebSession, target.web_session.id) is not None
        return

    check(result, 201)
    rid = result.json()["id"]
    listing = await client.get("admin/users", params={"q": "TARget"}, headers=auth)
    check(listing, 200)
    assert listing.json()["total"] == 1
    [record] = listing.json()["items"]
    assert record["id"] == target_id and record["is_service_banned"]
    assert [r["id"] for r in record["restrictions"]] == [rid]
    check(await client.get("auth/me", headers=headers(target)), 401)
    check(await client.post(path, headers=auth, json={}), 409, "already_banned")
    async with pg_sessions() as db:
        row = (await db.scalars(select(UserRestriction))).one()
        assert (row.id, row.user_id, row.created_by_user_id, row.kind, row.lifted_at) == (
            rid, target_id, actor_id, "service_ban", None,
        )
        renewed = await create_session(db, target_id)
        await db.commit()
    assert (await client.get("auth/me", headers=headers(renewed))).json()["can_write"] is False
    check(await client.delete(f"{path}/{rid}", headers=headers(renewed)), 403, "service_banned")
    check(await client.delete(f"admin/users/{actor_id}/restrictions/{rid}", headers=auth), 404, "not_found")
    async with pg_sessions() as db:
        assert (await db.get(UserRestriction, rid)).lifted_at is None
        assert (await db.scalars(select(ModerationAudit.action))).one() == "service_ban_created"
    for _ in range(2):
        check(await client.delete(f"{path}/{rid}", headers=auth), 204)
    audit = await client.get("admin/audit", params={"limit": 1}, headers=auth)
    check(audit, 200)
    assert audit.json()["total"] == 2
    [entry] = audit.json()["items"]
    assert entry["action"] == "service_ban_lifted"
    assert (entry["actor_user_id"], entry["target_user_id"]) == (actor_id, target_id)
    assert (await client.get("auth/me", headers=headers(renewed))).json()["can_write"] is True
    async with pg_sessions() as db:
        assert (await db.get(UserRestriction, rid)).lifted_at is not None
        assert list(await db.scalars(select(ModerationAudit.action).order_by(ModerationAudit.id))) == [
            "service_ban_created", "service_ban_lifted",
        ]


@pytest.mark.parametrize("scenario", ["duplicate", "different_users", "quota"])
async def test_concurrent_votes(api, pg_sessions, monkeypatch, scenario):
    client, game_id, _ = api
    first_id, first = await account(pg_sessions)
    second_game = "Celeste"
    if scenario != "different_users":
        second_id = first_id
        async with pg_sessions() as db:
            second = await create_session(db, first_id)
            if scenario == "quota":
                monkeypatch.setattr(rec, "RECOMMENDATIONS_LIMIT", 1)
                second_game = "Inside"
                other = await create_game(db, second_game)
            await db.commit()
    else:
        second_id, second = await account(pg_sessions, login="target")

    # Start both transactions on independent connections before taking the lock.
    ready = asyncio.Barrier(2)
    lock = rec._db_lock_recommender
    connections = set()

    async def simultaneous_lock(session, login):
        connections.add(await session.scalar(select(func.pg_backend_pid())))
        await ready.wait()
        await lock(session, login)

    monkeypatch.setattr(rec, "_db_lock_recommender", simultaneous_lock)
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        requests = [
            group.create_task(client.post("recommendations", headers=headers(issued),
                                          json={"query": title, "note": note}))
            for issued, title, note in [(first, "Celeste", "first"), (second, second_game, "second")]
        ]
    responses = [task.result() for task in requests]
    assert len(connections) == 2
    for response in responses:
        check(response, 200)
    outcomes = [response.json()["outcome"] for response in responses]
    if scenario == "duplicate":
        assert sorted(outcomes) == ["duplicate_vote", "voted"]
        winning_note = ["first", "second"][outcomes.index("voted")]
        assert await votes(pg_sessions) == [(first_id, game_id, winning_note)]
    elif scenario == "quota":
        assert outcomes == ["voted", "voted"]
        [remaining] = await votes(pg_sessions)
        assert remaining in [(first_id, game_id, "first"), (first_id, other.id, "second")]
        removed = "Inside" if remaining.game_id == game_id else "Celeste"
        assert sum(f"«{removed}» убрана" in r.json()["message"] for r in responses) == 1
    else:
        assert outcomes == ["voted", "voted"]
        assert await votes(pg_sessions) == [(first_id, game_id, "first"), (second_id, game_id, "second")]


@pytest.mark.parametrize("role,ban,allowed", [
    ("user", None, False), ("editor", None, True), ("admin", None, True),
    ("streamer", None, True), ("owner", None, True), ("admin", "service_ban", False),
    ("editor", "service_ban", False),
])
async def test_write_on_behalf_of_another_user(api, pg_sessions, role, ban, allowed):
    client, game_id, _ = api
    _, issued = await account(pg_sessions, role, ban=ban)
    target_id, _ = await account(pg_sessions, login="target")
    auth = headers(issued)
    result = await client.post("recommendations", headers=auth,
                               json={"query": "Celeste", "user_login": "Target"})
    check(result, 200 if allowed else 403)
    expected = [(target_id, game_id, None)]
    assert await votes(pg_sessions) == (expected if allowed else [])
    if not allowed:
        async with pg_sessions() as db:
            await db.execute(game_recommendations.insert().values(user_id=target_id, game_id=game_id))
            await db.commit()
    result = await client.delete(f"recommendations/{game_id}", params={"user_login": "target"}, headers=auth)
    check(result, 200 if allowed else 403)
    assert await votes(pg_sessions) == ([] if allowed else expected)


async def test_recommendations_are_unlimited_until_cap_is_enabled(api, pg_sessions, monkeypatch):
    client, game_id, _ = api
    uid, issued = await account(pg_sessions)
    monkeypatch.setattr(rec, "RECOMMENDATIONS_LIMIT", 0)
    async with pg_sessions() as db:
        games = [await create_game(db, f"Game {index}") for index in range(10)]
        await db.execute(
            game_recommendations.insert(),
            [dict(user_id=uid, game_id=game.id) for game in games],
        )
        extra = await create_game(db, "Another World")
        await db.commit()

    result = await client.post("recommendations", headers=headers(issued), json={"query": "Celeste"})
    check(result, 200)
    saved = await votes(pg_sessions)
    assert {row[1] for row in saved} == {game_id, *(game.id for game in games)}

    monkeypatch.setattr(rec, "RECOMMENDATIONS_LIMIT", 5)
    result = await client.post("recommendations", headers=headers(issued), json={"query": extra.name})
    check(result, 409)
    assert "при лимите 5" in result.json()["detail"]["message"]
    assert await votes(pg_sessions) == saved


async def test_late_duplicate_does_not_commit_quota_eviction(api, pg_sessions, monkeypatch):
    client, game_id, _ = api
    uid, issued = await account(pg_sessions)
    monkeypatch.setattr(rec, "RECOMMENDATIONS_LIMIT", 2)
    async with pg_sessions() as db:
        older = await create_game(db, "Inside")
        await db.execute(game_recommendations.insert(), [
            dict(user_id=uid, game_id=older.id, created_at=datetime(2025, 1, 1), recommendation_note="old"),
            dict(user_id=uid, game_id=game_id, created_at=datetime(2025, 1, 2), recommendation_note="keep"),
        ])
        await db.commit()

    # Simulate a stale pre-check, leaving the database constraint as the final guard.
    monkeypatch.setattr(rec, "_db_find_user_recommendation", AsyncMock(return_value=None))
    result = await client.post("recommendations", headers=headers(issued),
                               json={"query": "Celeste", "note": "replacement"})
    check(result, 200)
    assert result.json()["outcome"] == "duplicate_vote"
    assert set(await votes(pg_sessions)) == {(uid, older.id, "old"), (uid, game_id, "keep")}


@pytest.mark.parametrize("role,ban,users_status,audit_status", [
    (None, None, 401, 401),
    ("user", None, 403, 403),
    ("editor", None, 403, 403),
    ("admin", None, 200, 403),
    ("streamer", None, 200, 403),
    ("admin", "service_ban", 403, 403),
    ("owner", None, 200, 200),
])
async def test_admin_read_permissions(api, pg_sessions, role, ban, users_status, audit_status):
    client, _, channel_id = api
    auth = {}
    if role:
        _, issued = await account(pg_sessions, role, ban=ban)
        auth = {"Cookie": headers(issued)["Cookie"]}
    listing = await client.get("admin/users", params={"q": "9001"}, headers=auth)
    check(listing, users_status)
    if users_status == 200:
        assert [row["id"] for row in listing.json()["items"]] == [channel_id]
    else:
        assert set(listing.json()) == {"detail"}
    audit = await client.get("admin/audit", headers=auth)
    check(audit, audit_status)
    if audit_status != 200:
        assert set(audit.json()) == {"detail"}


@pytest.mark.parametrize("outcome,expected", [
    ("applied", "edited"), ("not_applied", "edit_failed"), ("manual", "reviewed"),
])
async def test_telegram_queue_and_review_permissions(api, pg_sessions, outcome, expected):
    from database.models import TelegramAnnouncementVod, TelegramPostEditOperation
    from telegram import announcements

    client, _, _ = api
    root = "admin/telegram/post-stream"
    editor_id, editor = await account(pg_sessions, "editor")
    _, viewer = await account(pg_sessions, "user", login="target")
    async with pg_sessions() as db:
        post_id = await announcements.record_post(
            db, chat_id=-1000000000000, message_id=42, media_kind=None, media_group_id=None,
            posted_at=datetime(2026, 1, 1), is_forward=False, text="before", caption=None, entities=[],
        )
        job = TelegramAnnouncementVod(announcement_id=post_id, stream_id="offline",
                                      stream_started_at=datetime(2026, 1, 1), status="resolved")
        db.add(job)
        await db.commit()
        body = {"run_id": job.id}
        response = await client.post(root + "/publish", json=body, headers=headers(editor))
        assert response.status_code in (200, 202), response.text
        await db.refresh(job)
        assert job.requested_by_user_id == editor_id
        assert job.publish_now_requested_at
        for route in ("publish", "check-vod", "restore"):
            check(await client.post(root + "/" + route, json=body, headers=headers(editor)), 409)
        check(await client.put(root + "/target", json={**body, "announcement_id": post_id},
                               headers=headers(editor)), 409)
        job.status = "needs_review"
        job.publish_now_requested_at = None
        op = TelegramPostEditOperation(job_id=job.id, announcement_id=post_id, kind="publish",
                                        status="needs_review", before_text="before", after_text="after")
        db.add(op)
        await db.commit()
        payload = {**body, "operation_id": op.id, "outcome": outcome}
        url = root + "/review"
        check(await client.post(url, json=payload, headers=headers(viewer)), 403)
        check(await client.post(url, json=payload, headers=headers(editor, csrf="wrong")), 403)
        check(await client.post(url, json={**payload, "operation_id": op.id + 1},
                                headers=headers(editor)), 409)
        check(await client.post(url, json=payload, headers=headers(editor)), 200)
        check(await client.post(url, json=payload, headers=headers(editor)), 409)
        await db.refresh(job)
        assert job.status == expected and job.check_at is None
        record = await db.scalar(select(TelegramPostEditOperation).where(
            TelegramPostEditOperation.kind == "review"
        ))
        assert (record.requested_by_user_id, record.status) == (editor_id, outcome)


async def test_telegram_panel_version(api, pg_sessions):
    from sqlalchemy import event
    from database.models import TelegramAnnouncementVod, TelegramAnnouncement
    from backend.repositories import telegram_post_edit as repo
    from telegram import announcements

    client, _, _ = api
    root = "admin/telegram/post-stream"
    probe = root + "/version"
    _, editor = await account(pg_sessions, "editor")
    _, viewer = await account(pg_sessions, "user", login="target")
    auth = headers(editor)
    check(await client.get(probe), 401)
    check(await client.get(probe, headers=headers(viewer)), 403)
    empty = (await client.get(probe, headers=auth)).json()
    async with pg_sessions() as db:
        when = datetime(2026, 1, 1)
        for i in range(50):
            post_id = await announcements.record_post(
                db, chat_id=-1000000000000, message_id=i + 1, media_kind=None,
                media_group_id=None, posted_at=when, is_forward=False,
                text="Тестовый анонс " * 30, caption=None, entities=[],
            )
        job = TelegramAnnouncementVod(announcement_id=post_id, stream_id="fake",
                                      stream_started_at=when, stream_ended_at=when, status="waiting")
        db.add(job)
        await db.commit()
        full = await client.get(root, headers=auth)
        check(full, 200)
        assert full.json()["target"]["id"] == job.id
        version = await client.get(probe, headers=auth)
        check(version, 200)
        assert version.json() == {"version": full.json()["version"]} != empty
        assert len(version.content) < 64
        print(f"Panel: {len(full.content)} bytes, version: {len(version.content)} bytes")
        queries = []

        def count(conn, cursor, statement, *args):
            queries.append(statement)

        engine = db.get_bind()
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert await repo.panel_version(db, None) == version.json()["version"]
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert len(queries) == 1 and "text_snapshot" not in queries[0]
        _, admin = await account(pg_sessions, "admin", login="second_editor")
        simultaneous = await asyncio.gather(*(
            client.get(probe, headers=headers(admin) if i % 2 else auth) for i in range(8)
        ))
        assert all(r.status_code == 200 and r.json() == version.json() for r in simultaneous)
        settings = await repo.get_settings(db)
        settings.header = "New template"
        await db.commit()
        template = (await client.get(probe, headers=auth)).json()
        assert template != version.json()
        post = await db.get(TelegramAnnouncement, post_id)
        post.manually_edited = True
        await db.commit()
        changed = (await client.get(probe, headers=auth)).json()
        assert changed != template
        job.status = "edited"
        await db.commit()
        edited = (await client.get(probe, headers=auth)).json()
        assert edited != changed
        db.add(TelegramAnnouncementVod(stream_id="next", stream_started_at=when,
                                      stream_ended_at=when, status="waiting"))
        await db.commit()
        assert (await client.get(probe, headers=auth)).json() != edited
        assert (await client.get(probe, params={"run_id": job.id}, headers=auth)).json() == edited
        assert (await client.get(probe, params={"run_id": -1}, headers=auth)).json() == empty
