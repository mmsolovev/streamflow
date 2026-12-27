"""No external clients: model retry, pagination and worker stop boundaries."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from config import settings
from pipeline.ingest import twitch_clips as clips
from services import clip_sync
from pipeline.orchestrator import refresh_clip_metrics as metrics, sync_clips
from services import vod_archive as sync_vods
from tests.test_clip_sync import FakeHTTP, FakeResponse


@pytest.mark.parametrize("status,description", [
    (401, "still returned 401"), (429, "retries exhausted"), (200, "invalid payload"),
])
async def test_clip_api_fails_closed(monkeypatch, status, description):
    monkeypatch.setattr(clips.asyncio, "sleep", AsyncMock())
    refresh = AsyncMock(return_value="rotated")
    monkeypatch.setattr(clips, "_refresh_token", refresh)
    http = FakeHTTP(FakeResponse(status, {"data": None}, {"Retry-After": "bad"}))
    headers = {}
    with pytest.raises(clips.TwitchClipAPIError, match=description):
        await clips.api_get(http, "test", headers, {}, client_id="client")
    if status == 401:
        refresh.assert_awaited_once()
        assert headers["Authorization"] == "Bearer rotated"
    else:
        refresh.assert_not_awaited()


async def test_clip_windows_page_split_and_deduplicate(monkeypatch):
    start = datetime(2026, 1, 1)
    response = AsyncMock(side_effect=[
        {"data": [{"id": "a"}], "pagination": {"cursor": "next"}},
        {"data": [{"id": "b"}]},
        {"data": [{"id": "a"}]},
        {"data": [{"id": "a"}, {"id": "b"}]},
    ])
    monkeypatch.setattr(clips, "api_get", response)
    monkeypatch.setattr(clips, "CLIP_RANGE_SPLIT_THRESHOLD", 2)

    async def fetch(delta):
        return await clips.fetch_clips_for_window(None, {}, "1", start, start + delta, client_id="client")

    assert await fetch(timedelta()) == []
    assert await fetch(timedelta(hours=2)) == [{"id": "a"}, {"id": "b"}]
    assert response.await_args_list[1].args[3]["after"] == "next"
    assert response.await_args_list[2].args[3]["ended_at"] == response.await_args_list[3].args[3]["started_at"]
    response = AsyncMock(return_value={"data": [{"id": "same"}]})
    monkeypatch.setattr(clips, "api_get", response)
    assert await fetch(timedelta(days=7)) == [{"id": "same"}]
    assert response.await_count == 2


async def test_backfill_stops_on_live_or_unchanged_cursor(monkeypatch):
    worker = AsyncMock()
    monkeypatch.setattr(sync_clips, "ClipArchiveSyncWorker", lambda: worker)
    live = AsyncMock(return_value=True)
    monkeypatch.setattr(sync_clips, "_stream_is_live", live)
    assert await sync_clips.run() == 0
    worker._sync_historical_backfill.assert_not_awaited()
    live.return_value = False
    cursor = AsyncMock(side_effect=[None, None, None, datetime(2020, 1, 1),
                                    datetime(2020, 1, 1), datetime(2020, 1, 1),
                                    None, datetime.max])
    monkeypatch.setattr(sync_clips, "_cursor", cursor)
    assert await sync_clips.run() == 1
    assert await sync_clips.run() == 2
    assert await sync_clips.run() == 1


async def test_metrics_stop_between_passes_without_purge(monkeypatch):
    live = AsyncMock(side_effect=[False, False, True])
    monkeypatch.setattr(metrics, "_stream_is_live", live)
    monkeypatch.setattr(metrics, "_clip_ids", AsyncMock(return_value=["missing"]))
    refresh = AsyncMock(return_value=(0, {"missing"}))
    purge = AsyncMock()
    monkeypatch.setattr(clip_sync, "refresh_clip_metrics", refresh)
    monkeypatch.setattr(clip_sync, "purge_deleted_clips", purge)
    await metrics.run(passes=3)
    refresh.assert_awaited_once_with(["missing"], return_missing=True)
    purge.assert_not_awaited()


@pytest.mark.parametrize("token", [None, "new"])
async def test_vod_lookup_refreshes_once_or_skips(monkeypatch, token):
    from services import token_service

    monkeypatch.setattr(settings, "TWITCH_ACCESS_TOKEN", "expired")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "demo")
    monkeypatch.setattr(settings, "CLIENT_ID", "client")
    monkeypatch.setattr(sync_vods, "fetch_user_id", AsyncMock(side_effect=[sync_vods.TwitchTokenExpiredError(), "1"]))
    monkeypatch.setattr(token_service, "try_refresh_token", AsyncMock(return_value=token))
    fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(sync_vods, "fetch_vods", fetch)
    result = await sync_vods._fetch_vods(Mock())
    if token:
        assert result == []
        assert fetch.await_args.kwargs == dict(client_id="client", access_token=token, user_id="1", strict_status=True)
    else:
        assert result is None
        fetch.assert_not_awaited()
    monkeypatch.setattr(settings, "CLIENT_ID", "")
    assert await sync_vods._fetch_vods(Mock()) is None


async def test_no_clip_credentials_or_ids(monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_ID", "")
    assert await clip_sync.refresh_clip_metrics([], return_missing=True) == (0, set())
    with pytest.raises(clips.TwitchClipAPIError):
        await clip_sync.refresh_clip_metrics(["one"])
    with pytest.raises(clips.TwitchClipAPIError):
        await clip_sync.sync_clips_window(datetime.min, datetime.max)


async def test_igdb_reauthorizes_and_reuses_normalized_result(monkeypatch):
    from database import sync_game_metadata as metadata, sync_genres_platforms as taxonomy

    headers = AsyncMock(return_value={"Authorization": "test"})
    monkeypatch.setattr(metadata, "build_igdb_auth_headers", headers)
    monkeypatch.setattr(taxonomy, "build_igdb_auth_headers", headers)
    monkeypatch.setattr(metadata.asyncio, "sleep", AsyncMock())
    http = Mock()
    payload = [{"id": 9, "name": "Example"}]
    http.post.side_effect = [FakeResponse(code, payload) for code in (401, 429, 200, 401, 200, 503)]
    state = metadata._get_state()
    assert await metadata._igdb_search(state, http, "Example") == payload[0]
    assert await metadata._igdb_search(state, http, "  EXAMPLE ") == payload[0]
    assert http.post.call_count == 3
    headers.assert_awaited_with(force_refresh=True)
    assert await taxonomy.fetch_genres(http) == payload
    assert await taxonomy.fetch_platforms(http) == []
