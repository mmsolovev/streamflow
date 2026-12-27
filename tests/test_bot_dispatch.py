"""Exercise the actual TwitchIO callbacks without constructing a network client."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.bot import Bot
from services import runtime


async def test_chat_ignores_foreign_echo_and_disabled_except_start(monkeypatch):
    bot = SimpleNamespace(_get_prefix="!", _bot_message_ids=set(),
                          chat_log_service=Mock(), process_commands=AsyncMock())
    monkeypatch.setattr(runtime, "BOT_ENABLED", True)
    msg = SimpleNamespace(source_broadcaster="other", id="1", text="!help", chatter=SimpleNamespace(name="bot"))
    await Bot.event_message(bot, msg)
    msg.source_broadcaster = None
    Bot.track_sent_message(bot, None)
    Bot.track_sent_message(bot, msg.id)
    await Bot.event_message(bot, msg)
    msg.id = "2"
    monkeypatch.setattr(runtime, "BOT_ENABLED", False)
    await Bot.event_message(bot, msg)
    bot.chat_log_service.enqueue_message.assert_not_called()
    bot.process_commands.assert_not_awaited()
    msg.text = "!СТАРТ"
    await Bot.event_message(bot, msg)
    bot.process_commands.assert_awaited_once_with(msg)
    bot.chat_log_service.enqueue_message.assert_called_once_with(msg, is_command=True)
    await Bot.event_command_invoked(bot, msg)
    bot.chat_log_service.enqueue_command.assert_called_once_with(msg)


@pytest.mark.parametrize("callback,topic", [
    (Bot.event_channel_update, "channel_update"),
    (Bot.event_stream_online, "stream_start"),
    (Bot.event_stream_offline, "stream_end"),
    (Bot.event_raid, "raid"),
    (Bot.event_follow, "follow"),
    (Bot.event_shoutout_create, "channel_shoutout_create"),
])
async def test_eventsub_topic_and_payload(callback, topic):
    bot = SimpleNamespace(eventsub_service=AsyncMock())
    payload = object()
    await callback(bot, payload)
    bot.eventsub_service.dispatch.assert_awaited_once_with(topic, payload)


@pytest.mark.parametrize("badge,helix_id", [(True, "first"), (True, None), (False, None)])
async def test_safe_context_sanitizes_and_tracks_only_sent_messages(monkeypatch, badge, helix_id):
    from core import context

    class LocalContext(context.SafeContext):
        channel = SimpleNamespace(name="Demo")

        def __init__(self):
            self._bot = Mock()

    monkeypatch.setattr(context.settings, "TWITCH_BOT_BADGE_CHANNELS", ["demo"] if badge else [])
    monkeypatch.setattr(context, "sanitize_outgoing_message", lambda value: "clean")
    helix = AsyncMock(return_value=helix_id)
    fallback = AsyncMock(return_value=SimpleNamespace(id="fallback"))
    reply = AsyncMock(return_value=SimpleNamespace(id="reply"))
    monkeypatch.setattr(context.chat_sender, "send_message", helix)
    monkeypatch.setattr(context.Context, "send", fallback)
    monkeypatch.setattr(context.Context, "reply", reply)
    ctx = LocalContext()
    await ctx.send("original", me=True)
    if badge:
        helix.assert_awaited_once_with("Demo", "clean")
    else:
        helix.assert_not_awaited()
    if helix_id:
        fallback.assert_not_awaited()
    else:
        fallback.assert_awaited_once_with("clean", me=True)
    ctx._bot.track_sent_message.assert_called_once_with(helix_id or "fallback")
    await ctx.reply("original")
    reply.assert_awaited_once_with("clean", me=False)
    ctx._bot.track_sent_message.assert_called_with("reply")
