import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from telegram import service, vod_service as vod


@pytest.fixture
def clients(monkeypatch):
    bot = SimpleNamespace(get_me=AsyncMock(), session=SimpleNamespace(close=AsyncMock()))
    dispatcher = Mock(start_polling=AsyncMock())
    http = SimpleNamespace(closed=False, close=AsyncMock())
    monkeypatch.setattr(service, "Bot", Mock(return_value=bot))
    monkeypatch.setattr(service, "Dispatcher", Mock(return_value=dispatcher))
    monkeypatch.setattr(service, "aiohttp", SimpleNamespace(ClientSession=Mock(return_value=http)))
    monkeypatch.setattr(service, "logger", Mock())
    return bot, dispatcher, http


@pytest.mark.parametrize("enabled,token,channel", [(False, "fake", -1), (True, "", -1), (True, "fake", "")])
async def test_no_start_without_configuration(clients, enabled, token, channel):
    app = service.TelegramService(enabled=enabled, token=token, channel_id=channel)
    await app.start()
    service.Bot.assert_not_called()
    assert app.bot is None


async def test_start_and_shutdown(clients, monkeypatch):
    bot, dispatcher, http = clients
    app = service.TelegramService(enabled=True, token="fake", channel_id=-1)
    app.process_due_jobs = AsyncMock()
    app._process_commands = AsyncMock()
    monkeypatch.setattr(app, "poll_interval_seconds", 3600)
    try:
        await app.start()
        await asyncio.sleep(0)
        bot.get_me.assert_awaited_once()
        dispatcher.start_polling.assert_awaited_once_with(
            bot, handle_signals=False, allowed_updates=["channel_post", "edited_channel_post"],
        )
        assert not app._command_task.done() and not app._poller_task.done()
    finally:
        await app.stop()
        await app.stop()
    bot.session.close.assert_awaited_once()
    http.close.assert_awaited_once()
    assert app.bot is app.dispatcher is app._http is None


async def test_failed_auth_closes_transport(clients):
    bot, _, _ = clients
    bot.get_me.side_effect = TimeoutError()
    app = service.TelegramService(enabled=True, token="fake", channel_id=-1)
    await app.start()
    assert app.bot is None
    bot.session.close.assert_awaited_once()
    service.Dispatcher.assert_not_called()


@pytest.mark.parametrize("method", ["fetch_user_id", "fetch_vods"])
@pytest.mark.parametrize("refreshed", ["new", None])
async def test_vod_token_refresh(monkeypatch, method, refreshed):
    monkeypatch.setattr(vod, "get_current_tokens", lambda: ("old", None))
    monkeypatch.setattr(vod, "try_refresh_token", AsyncMock(return_value=refreshed))
    archive = [{"id": "1", "stream_id": "42", "duration": "1h"},
               {"id": "2", "stream_id": "42", "duration": "2h"},
               {"id": "3", "stream_id": "43", "duration": "3h"}]
    for name, data in [("fetch_user_id", "10"), ("fetch_vods", archive)]:
        responses = [vod.TwitchTokenExpiredError(), data] if method == name else [data]
        monkeypatch.setattr(vod, name, AsyncMock(side_effect=responses))
    args = dict(session=object(), channel_login="test", stream_id="42", client_id="fake")
    if refreshed:
        result = await vod.fetch_vod_for_stream(**args)
        assert result["duration_minutes"] == 120
        assert getattr(vod, method).await_args.kwargs["access_token"] == "new"
    else:
        with pytest.raises(vod.VodLookupError):
            await vod.fetch_vods_for_stream(**args)
    vod.try_refresh_token.assert_awaited_once()


async def test_no_token_or_empty_archive(monkeypatch):
    args = dict(session=object(), channel_login="test", stream_id="42", client_id="fake")
    monkeypatch.setattr(vod, "get_current_tokens", lambda: (None, None))
    with pytest.raises(vod.VodLookupError):
        await vod.fetch_vods_for_stream(**args)
    monkeypatch.setattr(vod, "fetch_vods_for_stream", AsyncMock(return_value=[]))
    assert await vod.fetch_vod_for_stream(**args) is None
