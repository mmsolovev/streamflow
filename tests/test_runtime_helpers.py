from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from runtime import sampler, session as runtime_session, storage, utils


def test_create_new_session_initializes_histories_metrics_and_game_segment(monkeypatch):
    monkeypatch.setattr(runtime_session, "STREAM_RUNTIME_SAMPLE_SECONDS", 30)

    created = runtime_session.create_new_session(
        stream_id="123",
        started_at="2026-12-01T20:00:00+00:00",
        title="Stream title",
        category_name="Game",
        category_id="44",
        source="eventsub",
        broadcaster_id="7",
    )

    assert created["status"] == "active"
    assert created["stream_id"] == "123"
    assert created["broadcaster_id"] == "7"
    assert created["title_history"] == [
        {
            "title": "Stream title",
            "changed_at": "2026-12-01T20:00:00+00:00",
            "source": "eventsub",
        }
    ]
    assert created["category_history"][0]["category_name"] == "Game"
    assert created["game_segments"][0]["ended_at"] is None
    assert created["metrics"]["sample_interval_seconds"] == 30


def test_create_session_without_title_or_category_keeps_histories_empty():
    created = runtime_session.create_new_session(
        stream_id="1",
        started_at="2026-12-01T20:00:00+00:00",
        title=None,
        category_name=None,
        category_id=None,
        source="bootstrap",
        broadcaster_id=None,
    )

    assert created["title_history"] == []
    assert created["category_history"] == []
    assert created["game_segments"] == []
    assert created["category_id"] is None


def test_ensure_session_shape_fills_missing_legacy_fields_without_replacing_existing():
    legacy = {
        "title": "Old title",
        "collector": {"source": "legacy"},
        "metrics": {"viewer_samples": [{"viewer_count": 1}]},
    }

    runtime_session.ensure_session_shape(legacy)

    assert legacy["version"] == runtime_session.COLLECTOR_STATE_VERSION
    assert legacy["title_start"] == "Old title"
    assert legacy["collector"]["source"] == "legacy"
    assert legacy["collector"]["created_at"]
    assert legacy["metrics"]["viewer_samples"] == [{"viewer_count": 1}]
    assert legacy["metrics"]["follower_samples"] == []
    assert legacy["metrics"]["tt_compat"] == {}
    assert runtime_session.ensure_session_shape(None) is None


def test_runtime_utils_parse_duration_and_round_bucket_edges():
    assert utils.calculate_duration_minutes(None, "2026-12-01T20:00:00") is None
    assert utils.calculate_duration_minutes("bad", "2026-12-01T20:00:00") is None
    assert utils.calculate_duration_minutes(
        "2026-12-01T20:00:00+00:00", "2026-12-01T20:10:30+00:00"
    ) == 10.5
    assert utils.parse_iso("bad") is None

    start = datetime(2026, 12, 1, 10, 10, 59, 999)
    assert utils.floor_to_10min(start) == datetime(2026, 12, 1, 10, 10)
    assert utils.ceil_to_10min(datetime(2026, 12, 1, 10, 11, 59)) == datetime(2026, 12, 1, 10, 20)
    assert utils.ceil_to_10min(datetime(2026, 12, 1, 10, 20, 59)) == datetime(2026, 12, 1, 10, 20)
    assert utils.floor_to_10min_utc(datetime(2026, 12, 1, 10, 19, tzinfo=timezone.utc)) == datetime(2026, 12, 1, 10, 10, tzinfo=timezone.utc)
    assert utils.ceil_to_10min_utc(datetime(2026, 12, 1, 10, 11, tzinfo=timezone.utc)) == datetime(2026, 12, 1, 10, 20, tzinfo=timezone.utc)


def test_infer_session_end_time_uses_latest_available_activity():
    session = {
        "metrics": {
            "viewer_samples": [{"sampled_at": "2026-12-01T20:10:00+00:00"}],
            "follower_samples": [{"sampled_at": "2026-12-01T20:15:00+00:00"}],
        },
        "events": [{"timestamp": "2026-12-01T20:12:00+00:00"}],
        "collector": {"updated_at": "2026-12-01T20:14:00+00:00"},
    }

    assert utils.infer_session_end_time(session) == "2026-12-01T20:15:00+00:00"
    assert utils.infer_session_end_time({}) != ""


def test_runtime_storage_load_save_append_and_empty_file(tmp_path, monkeypatch):
    active = tmp_path / "active.json"
    completed = tmp_path / "completed.json"
    monkeypatch.setattr(storage, "ACTIVE_SESSION_FILE", active)
    monkeypatch.setattr(storage, "COMPLETED_SESSIONS_FILE", completed)

    assert storage.load_json(active, default={"fallback": True}) == {"fallback": True}
    payload = {"stream_id": "42", "collector": {}}
    storage.save_active_session(payload)
    assert storage.load_active_session() == payload

    storage.save_active_session(None)
    assert not active.exists()

    storage.append_completed_session(payload, "offline")
    stored = json.loads(completed.read_text(encoding="utf-8"))
    assert stored["version"] == storage.COLLECTOR_STATE_VERSION
    assert stored["sessions"][0]["collector"]["completion_reason"] == "offline"
    assert stored["sessions"][0]["collector"]["completed_at"]


@pytest.mark.asyncio
async def test_sampler_fetch_live_and_followers_success_and_empty(monkeypatch):
    stream = object()

    class Bot:
        bot_id = "bot-id"

        def __init__(self, streams):
            self.streams = streams
            self.route = None
            self._http = self.Http()

        async def fetch_streams(self, **kwargs):
            self.kwargs = kwargs
            return self.streams

        class Http:
            async def request_json(self, route):
                return {"total": "123"}

    bot = Bot([stream])
    assert await sampler.fetch_live_stream(bot) is stream
    assert bot.kwargs["type"] == "live"
    assert bot.kwargs["token_for"] == "bot-id"
    assert await sampler.fetch_live_stream(Bot([])) is None
    assert await sampler.fetch_followers_count(bot, 77) == 123


@pytest.mark.asyncio
async def test_sampler_follower_error_returns_none_and_refresh_retries(monkeypatch):
    class Bot:
        bot_id = "bot"

        class _Http:
            async def request_json(self, _route):
                raise RuntimeError("no permission")

        _http = _Http()

    assert await sampler.fetch_followers_count(Bot(), 9) is None

    fetch = AsyncMock(side_effect=[RuntimeError("expired"), "live"])
    refresh = AsyncMock(return_value="new-token")
    monkeypatch.setattr(sampler, "fetch_live_stream", fetch)
    monkeypatch.setattr(sampler, "try_refresh_token", refresh)
    monkeypatch.setattr(sampler.settings, "TWITCH_ACCESS_TOKEN", "old-token")

    assert await sampler.fetch_live_stream_with_refresh(Bot()) == "live"
    assert fetch.await_count == 2
    refresh.assert_awaited_once()
    assert sampler.settings.TWITCH_ACCESS_TOKEN == "new-token"

    monkeypatch.setattr(sampler, "fetch_live_stream", AsyncMock(side_effect=RuntimeError("expired")))
    monkeypatch.setattr(sampler, "try_refresh_token", AsyncMock(return_value=None))
    with pytest.raises(RuntimeError, match="expired"):
        await sampler.fetch_live_stream_with_refresh(Bot())


@pytest.mark.parametrize("raw", ["2026-07-01T09:00:00Z", "2026-07-01T12:00:00+03:00", "2026-07-01T09:00:00"])
def test_twitch_time_returns_naive_utc(raw):
    from utils.time_utils import parse_twitch_time
    assert parse_twitch_time(raw) == datetime(2026, 7, 1, 9)


@pytest.mark.parametrize("raw", ["", None, "invalid"])
def test_twitch_time_falls_back_to_current_time(raw, monkeypatch):
    from utils import time_utils
    now = datetime(2026, 7, 1, 9)
    monkeypatch.setattr(time_utils, "utc_now_naive", lambda: now)
    assert time_utils.parse_twitch_time(raw) == now
