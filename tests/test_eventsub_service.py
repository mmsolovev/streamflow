from datetime import UTC, datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, call

import pytest

from services import eventsub_service as es


@pytest.fixture
def service(monkeypatch):
    for key, value in {
        "TWITCH_PRIMARY_CHANNEL": "main", "TWITCH_NICK": "bot", "BOT_ID": "2",
        "TWITCH_ACCESS_TOKEN": "fake", "TWITCH_CHANNELS": ["main", "missing"],
        "TWITCH_BOT_BADGE_CHANNELS": ["MAIN"], "GAMES_SHEET_URL": "",
    }.items():
        monkeypatch.setattr(es.settings, key, value)
    bot = Mock(bot_id="2")
    bot.fetch_users = AsyncMock(return_value=[
        NS(name="Bot", id="2"), NS(name="MAIN", id="1", send_message=AsyncMock())
    ])
    bot.fetch_channel = AsyncMock(return_value=NS(title="Live", game_name="Hades", game_id=7))
    bot.subscribe_websocket = AsyncMock()
    bot.fetch_streams = AsyncMock()
    bot._http.request = AsyncMock()
    monkeypatch.setattr(es, "get_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(es, "RuntimeStreamCollector", Mock(return_value=Mock(
        bootstrap=AsyncMock(), handle_channel_update=AsyncMock(),
        handle_stream_online=AsyncMock(), handle_stream_offline=AsyncMock(),
    )))
    monkeypatch.setattr(es, "validate_token", AsyncMock(return_value={"scopes": ["user:read:chat"]}))
    monkeypatch.setattr(es, "find_game_lookup", AsyncMock(return_value=None))
    monkeypatch.setattr(es, "get_hltb_summary", AsyncMock(return_value=None))
    monkeypatch.setattr(es.chat_sender, "send_message", AsyncMock(return_value=True))
    monkeypatch.setattr(es, "asyncio", NS(sleep=AsyncMock()))
    monkeypatch.setattr(es, "time", NS(time=lambda: 5000))
    return es.EventSubService(bot)


async def test_setup_partial_failure(service):
    service.bot.subscribe_websocket.side_effect = [OSError(), None, None, None, None, None, None]
    await service.setup()
    assert service.connected
    assert (service.broadcaster_id, service.moderator_id) == (1, 2)
    assert service.channel_state == {"title": "Live", "category_name": "Hades", "category_id": "7"}
    service.collector.bootstrap.assert_awaited_once_with("1")
    assert service.subscriptions == {
        "channel.update": False, "stream.online": True, "stream.offline": True,
        "channel.raid.to": True, "channel.follow.v2": True,
        "channel.shoutout.create": True, "channel.chat.message.main": True,
    }
    payload = service.bot.subscribe_websocket.await_args.args[0]
    assert payload.condition == {"broadcaster_user_id": "1", "user_id": "2"}
    assert all(c.kwargs == {"as_bot": True} for c in service.bot.subscribe_websocket.await_args_list)
    assert {c.args[1] for c in service.logger.warning.call_args_list if "missing scope" in c.args[0]} == {
        "moderator:read:followers", "moderator:read:shoutouts",
    }


async def test_no_token(service, monkeypatch):
    monkeypatch.setattr(es.settings, "TWITCH_ACCESS_TOKEN", "")
    await service.setup()
    es.validate_token.assert_not_awaited()
    service.bot.fetch_users.assert_not_awaited()
    service.collector.bootstrap.assert_not_awaited()


async def test_no_working_subscription(service):
    es.validate_token.return_value = None
    service.bot.subscribe_websocket.side_effect = OSError()
    await service.setup()
    assert not service.connected
    assert len(service.subscriptions) == 7 and not any(service.subscriptions.values())


@pytest.mark.parametrize("users,reason", [
    ([], "Target channel"),
    ([NS(name="main", id="1")], "Bot account"),
    ([NS(name="main", id="1"), NS(name="bot", id="3")], "BOT_ID mismatch"),
])
async def test_bad_identity_stops_setup(service, users, reason):
    service.bot.fetch_users.return_value = users
    with pytest.raises(RuntimeError, match=reason):
        await service.setup()
    service.bot.subscribe_websocket.assert_not_awaited()


@pytest.mark.parametrize("streams", [[], [NS(id="42")], TimeoutError()])
async def test_stream_lifecycle(service, streams):
    service.bot.fetch_streams.side_effect = [streams]
    event = NS(broadcaster=NS(name="main"), started_at=datetime.now(UTC), type="live")
    await service.dispatch("stream_start", event)
    snapshot = streams[0] if isinstance(streams, list) and streams else None
    service.collector.handle_stream_online.assert_awaited_once_with(event, stream_snapshot=snapshot)
    follow = NS(user=NS(name="fan"), broadcaster=event.broadcaster, followed_at=event.started_at)
    await service.dispatch("follow", follow)
    service.collector.handle_follow.assert_called_once_with(follow)
    await service.dispatch("unknown", event)
    await service.dispatch("stream_end", event)
    service.collector.handle_stream_offline.assert_awaited_once_with()


async def test_only_new_game_announced_but_collector_sees_every_update(service):
    await service.prime_channel_state(1)
    events = [NS(broadcaster=NS(name="main"), title="New", category_name=name, category_id=key)
              for name, key in [("Hades", "7"), ("Just Chatting", "8"), ("Inside", "9"), ("Inside", "9")]]
    for event in events:
        await service.dispatch("channel_update", event)
    assert service.collector.handle_channel_update.await_args_list == [call(e) for e in events]
    es.chat_sender.send_message.assert_awaited_once_with("main", "Игра: Inside | На канале впервые")
    service.bot.fetch_users.assert_not_awaited()
    assert service.channel_state == {"title": "New", "category_name": "Inside", "category_id": "9"}


async def test_announcement_fallback(service, monkeypatch):
    monkeypatch.setattr(es.settings, "GAMES_SHEET_URL", "https://example.org")
    es.find_game_lookup.return_value = NS(
        name="Hades", streams_count=3, rank=5, last_stream=datetime(2026, 1, 1, 12), hours_streamed=1.5,
    )
    es.get_hltb_summary.return_value = "Hades по HowLongToBeat 12 ч | Extra"
    es.chat_sender.send_message.return_value = False
    service.bot.fetch_users.return_value.reverse()
    await service.announce_game_change("Hades")
    message = es.chat_sender.send_message.await_args.args[1]
    for part in ("Было стримов по игре: 3", "01.01.2026", "1 ч 30 м (#5)", "HLTB 12 ч", "https://example.org"):
        assert part in message
    service.bot.fetch_users.return_value[0].send_message.assert_awaited_once_with(
        message, sender=service.bot.create_partialuser.return_value, token_for="2",
    )


def raid(login="Guest", viewers=50):
    return NS(from_broadcaster=NS(name=login, id="3"), to_broadcaster=NS(name="main"), viewer_count=viewers)


@pytest.mark.parametrize("event", [raid(viewers=49), raid("MAIN")])
async def test_ineligible_raid(service, event):
    await service.dispatch("raid", event)
    es.asyncio.sleep.assert_not_awaited()
    service.bot._http.request.assert_not_awaited()


async def test_raid_threshold_duplicate_and_global_cooldown(service):
    service.broadcaster_id, service.moderator_id = 1, 2
    service.recent_raids = {"guest": 3199}
    await service.dispatch("raid", raid())
    assert service.next_shoutout_available_at == 5120
    await service.dispatch("raid", raid("other"))
    service.next_shoutout_available_at = 0
    await service.dispatch("raid", raid("GUEST"))
    es.asyncio.sleep.assert_awaited_once()
    service.bot._http.request.assert_awaited_once()
    route = service.bot._http.request.await_args.args[0]
    assert route.method == "POST"
    assert route.params == {"from_broadcaster_id": "1", "moderator_id": "2", "to_broadcaster_id": "3"}


async def test_external_shoutout_blocks_raid(service):
    event = NS(broadcaster=NS(name="main"), to_broadcaster=NS(name="other"),
               viewer_count=100, cooldown_until=datetime.fromtimestamp(5060, UTC))
    await service.dispatch("channel_shoutout_create", event)
    await service.dispatch("raid", raid())
    assert service.next_shoutout_available_at == 5060
    es.asyncio.sleep.assert_not_awaited()


async def test_shoutout_errors(service):
    with pytest.raises(RuntimeError, match="not initialized"):
        await service.send_shoutout(3, "guest")
    service.broadcaster_id, service.moderator_id = 1, 2
    service.bot._http.request.side_effect = OSError("offline")
    await service.dispatch("raid", raid())
    assert service.last_shoutout_at == service.next_shoutout_available_at == 0
    assert "Helix shoutout request failed" in str(service.logger.warning.call_args.args[-1])


async def test_channel_lookup_failure_does_not_abort_other_subscriptions(service):
    service.bot.fetch_users.side_effect = [TimeoutError(), [NS(name="missing", id="9")]]
    results = await service.subscribe_topics(1, 2)
    assert "channel.chat.message.main" not in results
    assert results["channel.chat.message.missing"]


async def test_failed_fallback_logged_without_repeating_announcement(service):
    es.chat_sender.send_message.return_value = False
    service.bot.fetch_users.side_effect = TimeoutError()
    event = NS(broadcaster=NS(name="main"), category_name="Hades", category_id="7", title="Live")
    await service.dispatch("channel_update", event)
    await service.dispatch("channel_update", event)
    service.bot.fetch_users.assert_awaited_once()
    assert "game-change send failed" in service.logger.warning.call_args.args[0]


@pytest.mark.parametrize("hours,expected", [(None, "н/д"), (2, "2 ч"), (0.5, "30 м")])
async def test_partial_history_without_playtime_estimate(service, hours, expected):
    es.find_game_lookup.return_value = NS(
        name="Inside", streams_count=1, rank=None, last_stream=None, hours_streamed=hours,
    )
    es.get_hltb_summary.return_value = "Inside по HowLongToBeat неизвестно | Extra 10 ч"
    message = await service.build_game_change_message("Inside")
    assert message.endswith(f"Последний стрим: н/д | Времени в игре: {expected}")


@pytest.mark.parametrize("summary", ["", "Не найдено"])
def test_no_hltb_header(summary):
    assert es.EventSubService._format_hltb_for_game_change(summary) is None
