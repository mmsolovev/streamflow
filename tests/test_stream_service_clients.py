import asyncio
from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from services import chatter_presence_service as presence, clip_archive_sync_service as archive
from services import seventv_service as tv, vip_steal_service as vip


@pytest.fixture
def client(monkeypatch):
    http = Mock()
    monkeypatch.setattr(vip.aiohttp, "ClientSession", Mock(return_value=nullcontext(http)))
    from services.twitch import vip as vip_client
    monkeypatch.setattr(vip_client, "get_backend_settings", lambda: SimpleNamespace(twitch_client_id="client"))
    monkeypatch.setattr(presence, "get_current_tokens", lambda: ("bot-token", None))
    monkeypatch.setattr(presence, "try_refresh_token", AsyncMock(return_value="fresh"))
    monkeypatch.setattr(presence.settings, "TWITCH_CHATTERS_MODERATOR_LOGIN", "bot")
    monkeypatch.setattr(presence.settings, "TWITCH_CHATTERS_CHANNEL", "Main")
    return http


def response(status, body=None):
    return nullcontext(SimpleNamespace(status=status, json=AsyncMock(return_value=body),
                                       text=AsyncMock(return_value="error")))


async def test_helix_refresh_once(client, monkeypatch):
    monkeypatch.setattr(presence, "validate_token", AsyncMock(side_effect=[
        None, {"login": "Bot", "user_id": "2"},
    ]))
    client.get.side_effect = [response(401), response(200, {"data": [{"id": "1"}]})]
    assert await presence._resolve_channel_and_moderator() == ("1", "main", "2")
    assert presence.try_refresh_token.await_count == 2
    assert client.get.call_args.kwargs["params"] == {"login": "main"}
    client.get.side_effect = [response(401), response(401)]
    with pytest.raises(RuntimeError, match="401"):
        await presence._helix_get("/users", {})
    assert client.get.call_count == 4
    assert presence.format_last_seen(datetime(2026, 1, 1, 22)) == "02.01.2026 01:00"


@pytest.mark.parametrize("identity,reason", [
    (None, "validated"), ({"user_id": 1, "login": "other"}, "expected"),
    ({"user_id": 1, "login": "Bot"}, "not found"),
])
async def test_channel_identity_errors(client, monkeypatch, identity, reason):
    monkeypatch.setattr(presence, "validate_token", AsyncMock(return_value=identity))
    client.get.return_value = response(200, {})
    with pytest.raises(RuntimeError, match=reason):
        await presence._resolve_channel_and_moderator()


async def test_missing_token(client, monkeypatch):
    monkeypatch.setattr(presence.settings, "TWITCH_ACCESS_TOKEN", None)
    monkeypatch.setattr(presence, "get_current_tokens", lambda: (None, None))
    with pytest.raises(RuntimeError, match="TWITCH_TOKEN"):
        await presence._resolve_channel_and_moderator()
    with pytest.raises(RuntimeError, match="TWITCH_TOKEN"):
        await presence._helix_get("/users", {})
    client.get.assert_not_called()


async def test_vip_helix_payloads(client):
    api = vip.TwitchVipApi("streamer")
    reward = {"id": "reward"}
    client.request.return_value = response(200, {"data": [reward]})
    assert await api.list_rewards("1") == [reward]
    assert await api.create_reward("1", "VIP", 500) == reward
    assert client.request.call_args.kwargs["json"]["should_redemptions_skip_request_queue"] is False
    await api.update_reward("1", "reward", cost=100, paused=True, prompt="link", user_input_required=True)
    assert client.request.call_args.kwargs["json"]["is_user_input_required"]
    await api.list_unfulfilled("1", "reward")
    assert client.request.call_args.kwargs["params"]["status"] == "UNFULFILLED"
    await api.update_redemption("1", "reward", "redeem", "CANCELED")
    assert client.request.call_args.kwargs["json"] == {"status": "CANCELED"}
    await api.timeout("1", "1", "2", 60)
    assert client.request.call_args.kwargs["json"]["data"]["duration"] == 60
    client.request.return_value = response(200, {"data": [{"user_id": "2"}]})
    assert await api.is_vip("1", "2")
    assert client.request.call_args.kwargs["params"] == {"broadcaster_id": "1", "user_id": "2"}
    assert not await api.is_vip("1", "3")
    client.request.return_value = response(204)
    await api.add_vip("1", "2")
    await api.remove_vip("1", "2")
    assert [c.args[0] for c in client.request.call_args_list[-2:]] == ["POST", "DELETE"]
    client.request.return_value = response(403, {"message": "denied"})
    with pytest.raises(vip.TwitchVipError) as error:
        await api.add_vip("1", "2")
    assert error.value.status == 403


async def test_seventv_graphql(client):
    api = tv.SevenTvApi("test")
    client.post.side_effect = [
        response(200, {"data": {"emotes": {"emote": {"defaultName": "Smile"}}}}),
        response(200, {"data": {"emoteSets": {"emoteSet": {"capacity": 20}}}}),
        response(200, {"data": {}}), response(200, {"data": {}}),
    ]
    assert (await api.get_emote("1"))["defaultName"] == "Smile"
    assert (await api.get_set("set"))["capacity"] == 20
    await api.add_emote("set", "1", "Smile")
    await api.remove_emote("set", "1", "Smile")
    for action, request in zip(["addEmote", "removeEmote"], client.post.call_args_list[-2:]):
        payload = request.kwargs["json"]
        assert action in payload["query"]
        assert payload["variables"] == {"setId": "set", "emote": {"emoteId": "1", "alias": "Smile"}}


@pytest.mark.parametrize("method,status,body", [
    ("get_set", 500, {}), ("get_set", 200, {"errors": [{"message": "unavailable"}]}),
    ("get_set", 200, {}), ("get_emote", 200, {"data": {"emotes": {"emote": {"deleted": True}}}}),
])
async def test_graphql_rejects_errors_and_missing_data(client, method, status, body):
    with pytest.raises(tv.SevenTvError):
        client.post.return_value = response(status, body)
        await getattr(tv.SevenTvApi("test"), method)("id")


@pytest.mark.parametrize("module,worker_type,action", [
    (vip, vip.VipStealWorker, "_worker_tick"),
    (tv, tv.SevenTvWorker, "_tick"),
    (presence, presence.ChatterPresenceSyncWorker, "sync_chatters_once"),
    (archive, archive.ClipArchiveSyncWorker, "_recover_recent_finalizations"),
])
async def test_worker_start_once_and_cancel(module, worker_type, action, monkeypatch):
    monkeypatch.setattr(module, "get_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(module, "logger", Mock(), raising=False)
    worker = worker_type()
    entered = asyncio.Event()

    async def wait_for_stop(*args):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(worker if module is archive else module, action, wait_for_stop)
    await worker.stop()
    await worker.start()
    task = worker._task
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        await worker.start()
        assert worker._task is task
    finally:
        await worker.stop()
    assert worker._task is None and task.cancelled()


@pytest.mark.parametrize("failure,delay", [(True, 300), (False, 600)])
async def test_presence_poll_backoff(monkeypatch, failure, delay):
    worker = presence.ChatterPresenceSyncWorker(600)
    monkeypatch.setattr(presence, "logger", Mock())
    monkeypatch.setattr(presence, "time", SimpleNamespace(monotonic=lambda: 10))
    monkeypatch.setattr(presence, "sync_chatters_once", AsyncMock(side_effect=TimeoutError() if failure else None))

    async def finish(seconds):
        assert seconds == 60
        worker._stopping = True

    monkeypatch.setattr(presence, "asyncio", SimpleNamespace(sleep=finish, CancelledError=asyncio.CancelledError))
    await worker._run()
    assert worker._next_sync_at == 10 + delay


async def test_vip_roster_pagination(client):
    api = vip.TwitchVipApi("streamer")
    first = {"user_id": "1"}
    second = {"user_id": "2"}
    client.request.side_effect = [
        response(200, {"data": [first], "pagination": {"cursor": "next"}}),
        response(200, {"data": [first, second], "pagination": {}}),
    ]
    assert await api.list_vips("99") == [first, second]
    assert client.request.call_args.kwargs["params"] == {
        "broadcaster_id": "99", "first": 100, "after": "next",
    }


async def test_public_seventv_catalog(client):
    from services.seventv_catalog import Catalog

    catalog = Catalog()
    item = {"id": "a", "defaultName": "Winter", "tags": ["christmas"]}

    def page(alias):
        return response(200, {"data": {"emoteSets": {"emoteSet": {
            "id": "set", "name": "Test", "capacity": 10,
            "emotes": {"pageCount": 2, "totalCount": 2, "items": [{"alias": alias, "addedAt": "2024-01-01T03:00:00+03:00", "emote": item}]},
        }}}})

    client.post.side_effect = [
        response(200, {"data": {"users": {"userByConnection": {"style": {"activeEmoteSetId": "set"}}}}}),
        page("Snow"), page("SNOW"),
        response(200, {"data": {"emotes": {"search": {"items": [item], "totalCount": 1, "pageCount": 1}}}}),
        response(200, {"data": {"users": {"userByConnection": None}}}),
        response(200, {"data": {"emoteSets": {"emoteSet": None}}}),
    ]
    assert await catalog.active_id("42") == "set"
    result = await catalog.read_set("set")
    assert result["items"][0]["added_at"].isoformat() == "2024-01-01T00:00:00"
    assert [x["alias"] for x in result["items"]] == ["Snow", "SNOW"]
    assert client.post.call_args.kwargs["json"]["variables"]["page"] == 2
    assert (await catalog.search("christmas", "", 1))["items"][0]["alias"] == "Winter"
    assert client.post.call_args.kwargs["json"]["variables"]["tags"] == ["christmas"]
    assert await catalog.active_id("43") is None
    assert await catalog.read_set("missing") is None
    assert all("Authorization" not in call.kwargs["headers"] for call in client.post.call_args_list)


async def test_seventv_choices_only_include_streamer_owned_sets(client):
    from services.seventv_catalog import Catalog

    catalog = Catalog()
    user = {"id": "channel", "mainConnection": {"platformUsername": "demo"}, "emoteSets": [
        {"id": "one", "name": "Winter", "owner": {"id": "channel"}, "emotes": {"totalCount": 7}},
        {"id": "other", "owner": {"id": "editor"}},
        {"id": "unknown", "owner": None},
    ]}
    client.post.side_effect = [
        response(200, {"data": {"users": {"userByConnection": user}}}),
        response(200, {"data": {"users": {"userByConnection": None}}}),
    ]
    assert await catalog.streamer_sets("123") == [dict(id="one", name="Winter", owner="demo", count=7)]
    assert "Authorization" not in client.post.call_args.kwargs["headers"]
    assert client.post.call_args.kwargs["json"]["variables"] == {"channel": "123"}
    assert await catalog.streamer_sets("123") == []


async def test_seventv_history_filters_profile_feed(client):
    from services.seventv_catalog import Catalog

    event = dict(id="1", targetId="winter", createdAt="2026-01-01T03:00:00+03:00")
    feed = [
        dict(event, data=dict(__typename="EventEmoteSetDataRenameEmote", renamedEmoteId="x",
                              oldAlias="cat", newAlias="Cat")),
        dict(event, data=dict(__typename="EventEmoteSetDataRemoveEmote", removedEmoteId="x")),
        dict(event, data=dict(__typename="EventEmoteSetDataAddEmote", addedEmoteId="y", alias="Dog")),
    ] + [{}] * 97
    client.post.return_value = response(200, {"data": {"users": {"userByConnection": {"relatedEvents": feed, "events": [
        dict(event, data=dict(oldEmoteSetId="before", newEmoteSetId="after")), dict(event, data={}),
    ]}}}})
    result = await Catalog().history("123", 2)
    assert result["switches"][0]["new_set_id"] == "after"
    assert result["has_more"]
    rename, removal, added = result["items"]
    assert rename["created_at"].isoformat() == "2026-01-01T00:00:00"
    assert (rename["old_alias"], rename["alias"]) == ("cat", "Cat")
    assert removal["alias"] is None and removal["emote_id"] == "x"
    assert added["alias"] == "Dog"
    assert client.post.call_args.kwargs["json"]["variables"] == {"channel": "123", "page": 2}
