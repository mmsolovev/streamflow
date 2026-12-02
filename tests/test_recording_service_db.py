"""DB-логика реестра записей стримов на fake-сессии (без PostgreSQL)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import recording_service


class FakeScalars:
    def __init__(self, rows):
        self._rows = list(rows)

    def first(self):
        return self._rows[0] if self._rows else None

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


class FakeSession:
    def __init__(self, results=(), get_map=None):
        self.results = iter(results)
        self.get_map = get_map or {}
        self.added = []
        self.deleted = []
        self.flushes = 0

    async def execute(self, _stmt):
        return next(self.results)

    async def get(self, model, key):
        return self.get_map.get((model, key))

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flushes += 1
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = len(self.added)

    async def delete(self, obj):
        self.deleted.append(obj)


def _recording(**overrides):
    values = dict(
        id=1,
        stream_id=10,
        source="twitch",
        url="https://www.twitch.tv/videos/1",
        twitch_video_id="1",
        twitch_stream_id="100",
        title="Title",
        duration_minutes=60,
        views_count=5,
        recorded_at=datetime(2026, 12, 1, 20),
        is_available=True,
        created_at=datetime(2026, 12, 1, 21),
        updated_at=datetime(2026, 12, 1, 21),
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def test_recording_get_by_id_and_find_recording(monkeypatch):
    row = _recording()
    db = FakeSession(get_map={(recording_service.StreamRecording, 1): row})

    assert asyncio.run(recording_service.get_by_id(db, 1)) is row

    db = FakeSession([FakeResult(scalars_rows=[row])])
    assert (
        asyncio.run(
            recording_service.find_recording(db, url="https://www.twitch.tv/videos/1")
        )
        is row
    )

    db = FakeSession()
    assert asyncio.run(recording_service.find_recording(db, url=None)) is None


@pytest.mark.asyncio
async def test_upsert_recording_returns_none_without_url():
    assert await recording_service.upsert_recording(FakeSession(), stream_id=1, url="") is None


@pytest.mark.asyncio
async def test_upsert_recording_creates_row_and_preview(monkeypatch):
    db = FakeSession([FakeResult(scalars_rows=[])])
    preview = AsyncMock()
    monkeypatch.setattr(
        "services.media_asset_service.set_recording_twitch_preview", preview
    )

    result = await recording_service.upsert_recording(
        db,
        stream_id=10,
        url="https://www.twitch.tv/videos/1",
        twitch_stream_id="0",
        title="Title",
        duration_minutes=60,
        recorded_at="2026-12-01T20:00:00Z",
        views_count=5,
        thumbnail_url="http://thumb",
    )

    assert result is db.added[0]
    assert result.stream_id == 10
    assert result.twitch_stream_id is None
    assert result.twitch_video_id == "1"
    assert result.recorded_at == datetime(2026, 12, 1, 20)
    preview.assert_awaited_once_with(db, recording_id=result.id, url="http://thumb")


@pytest.mark.asyncio
async def test_upsert_recording_updates_changed_fields_and_rebinds(monkeypatch):
    row = _recording(
        stream_id=99,
        url="old-url",
        twitch_video_id="old",
        twitch_stream_id="old-b",
    )
    db = FakeSession([FakeResult(scalars_rows=[row])])
    preview = AsyncMock()
    monkeypatch.setattr(
        "services.media_asset_service.set_recording_twitch_preview", preview
    )

    result = await recording_service.upsert_recording(
        db,
        stream_id=10,
        url="https://www.twitch.tv/videos/2",
        twitch_stream_id="200",
        title="New",
        duration_minutes=90,
        views_count=7,
        recorded_at=datetime(2026, 12, 2),
        is_available=False,
        thumbnail_url="http://new-thumb",
    )

    assert result is row
    assert row.url == "https://www.twitch.tv/videos/2"
    assert row.twitch_video_id == "2"
    assert row.twitch_stream_id == "200"
    assert row.stream_id == 10
    assert row.title == "New"
    assert row.duration_minutes == 90
    assert row.views_count == 7
    assert row.recorded_at == datetime(2026, 12, 2)
    assert row.is_available is False
    assert row.updated_at is not None
    preview.assert_awaited_once()


@pytest.mark.asyncio
async def test_upsert_recording_keeps_unchanged_fields(monkeypatch):
    row = _recording()
    db = FakeSession([FakeResult(scalars_rows=[row])])
    preview = AsyncMock()
    monkeypatch.setattr(
        "services.media_asset_service.set_recording_twitch_preview", preview
    )

    result = await recording_service.upsert_recording(
        db,
        stream_id=10,
        url=row.url,
        twitch_stream_id=row.twitch_stream_id,
        twitch_video_id=row.twitch_video_id,
        title=row.title,
        duration_minutes=row.duration_minutes,
        views_count=row.views_count,
        recorded_at=row.recorded_at,
    )

    assert result is row
    assert row.updated_at == datetime(2026, 12, 1, 21)
    preview.assert_awaited_once()


@pytest.mark.asyncio
async def test_upsert_from_vod_delegates(monkeypatch):
    upsert = AsyncMock(return_value="row")
    monkeypatch.setattr(recording_service, "upsert_recording", upsert)

    result = await recording_service.upsert_from_vod(
        FakeSession(), stream_id=3, vod={"id": "9", "url": "u"}
    )

    assert result == "row"
    kwargs = upsert.await_args.kwargs
    assert kwargs["stream_id"] == 3
    assert kwargs["url"] == "u"
    assert kwargs["twitch_video_id"] == "9"


@pytest.mark.asyncio
async def test_link_recording_to_job_and_ensure_stream():
    db = FakeSession([FakeResult(scalar=7)])
    assert await recording_service.link_recording_to_job(
        db, stream_db_id=None, twitch_stream_id="100"
    ) == 7
    assert await recording_service.link_recording_to_job(
        db, stream_db_id=None, twitch_stream_id=None
    ) is None

    db = FakeSession([FakeResult(scalar=None)])
    stream_id = await recording_service.ensure_stream(
        db,
        twitch_stream_id="100",
        started_at="2026-12-01T20:00:00Z",
        ended_at="2026-12-01T22:00:00Z",
    )
    created = db.added[0]
    assert stream_id == created.id
    assert created.external_id == "100"
    assert created.started_at == datetime(2026, 12, 1, 20)
    assert created.ended_at == datetime(2026, 12, 1, 22)


@pytest.mark.asyncio
async def test_urls_for_stream_filters_empty_urls():
    db = FakeSession(
        [
            FakeResult(
                scalars_rows=[
                    SimpleNamespace(url="a"),
                    SimpleNamespace(url=None),
                    SimpleNamespace(url="b"),
                ]
            )
        ]
    )

    assert await recording_service.urls_for_stream(db, 1) == ["a", "b"]


@pytest.mark.asyncio
async def test_mark_missing_unavailable_handles_present_stale_and_telegram_refs():
    present = _recording(id=1, url="keep", twitch_video_id="1", is_available=False)
    stale_with_tg = _recording(id=2, url="stale", twitch_video_id="2")
    stale_orphan = _recording(id=3, url="orphan", twitch_video_id="3")

    db = FakeSession(
        [
            FakeResult(scalars_rows=[present, stale_with_tg, stale_orphan]),
            FakeResult(rows=[SimpleNamespace(recording_id=2, stream_db_id=None, stream_id=None)]),
        ]
    )

    changed = await recording_service.mark_missing_unavailable(
        db, keep_urls=["keep"], keep_video_ids=[]
    )

    assert changed == 3
    assert present.is_available is True
    assert stale_with_tg.is_available is False
    assert stale_orphan in db.deleted


@pytest.mark.asyncio
async def test_mark_missing_unavailable_returns_early_without_stale():
    present = _recording(id=1, url="keep", is_available=True)
    db = FakeSession([FakeResult(scalars_rows=[present])])

    assert await recording_service.mark_missing_unavailable(db, keep_urls=["keep"]) == 0
    assert db.deleted == []
