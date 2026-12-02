from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from services import stats_aggregation_service as aggregation
from services import stats_history


class _Result:
    def __init__(self, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def all(self):
        return self.rows

    def scalars(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def scalar_one_or_none(self):
        return self.scalar


class _Session:
    def __init__(self, results=()):
        self.results = iter(results)
        self.execute_calls = []
        self.flush_calls = 0

    async def execute(self, statement):
        self.execute_calls.append(statement)
        return next(self.results)

    async def flush(self):
        self.flush_calls += 1


def _aggregate_row(**overrides):
    values = {
        "game_id": 8,
        "duration": 12.6,
        "streams_count": 2,
        "last_stream": datetime(2026, 9, 1),
        "max_viewers": 400,
        "weighted_viewer_sum": 1200.0,
        "viewer_duration_minutes": 60,
        "viewer_unknown_rows": 0,
        "followers_gained": 3,
        "follower_duration_minutes": 60,
        "follower_unknown_rows": 0,
        "duration_unknown_rows": 0,
        "peak_unknown_rows": 0,
    }
    values.update(overrides)
    return tuple(values.values())


def _stats_row(**overrides):
    values = {
        "game_id": 8,
        "duration_minutes": 10,
        "streams_count": 1,
        "last_stream": datetime(2026, 8, 1),
        "max_viewers": 200,
        "avg_viewers": 20,
        "followers_per_hour": 1.0,
        "synced_at": None,
        "runtime_synced_at": None,
        "last_change_batch_id": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_load_aggregates_maps_row_and_rounds_duration():
    session = _Session([_Result([_aggregate_row(duration=12.6)])])

    result = asyncio.run(aggregation._load_aggregates(session, [8]))

    assert result[8]["duration_minutes"] == 13
    assert result[8]["streams_count"] == 2
    assert result[8]["weighted_viewer_sum"] == 1200
    assert result[8]["peak_unknown_rows"] == 0


@pytest.mark.asyncio
async def test_load_aggregates_handles_bad_duration_and_null_totals():
    row = list(_aggregate_row(duration="invalid", streams_count=None, weighted_viewer_sum=None))
    session = _Session([_Result([tuple(row)])])

    result = await aggregation._load_aggregates(session, [8])

    assert result[8]["duration_minutes"] == 0
    assert result[8]["streams_count"] == 0
    assert result[8]["weighted_viewer_sum"] == 0


@pytest.mark.asyncio
async def test_game_aggregates_filters_invalid_ids_and_short_circuits_empty():
    session = _Session([_Result([_aggregate_row()])])

    assert await aggregation.game_aggregates(session, [None, 0, -1]) == {}
    assert session.execute_calls == []

    result = await aggregation.game_aggregates(session, [8, 8, None, 0])
    assert list(result) == [8]
    assert len(session.execute_calls) == 1


def test_empty_aggregate_contains_all_expected_zero_defaults():
    assert aggregation._empty_aggregate() == {
        "duration_minutes": 0,
        "streams_count": 0,
        "last_stream": None,
        "max_viewers": None,
        "weighted_viewer_sum": 0,
        "viewer_duration_minutes": 0,
        "viewer_unknown_rows": 0,
        "followers_gained": 0,
        "follower_duration_minutes": 0,
        "follower_unknown_rows": 0,
        "duration_unknown_rows": 0,
        "peak_unknown_rows": 0,
    }


@pytest.mark.asyncio
async def test_recompute_game_stats_skips_empty_ids():
    session = _Session()

    assert await aggregation.recompute_game_stats(session, [None, 0, -2]) is None
    assert session.execute_calls == []


@pytest.mark.asyncio
async def test_recompute_game_stats_applies_changes_and_marks_runtime_sync(monkeypatch):
    row = _stats_row()
    batch = SimpleNamespace(id=22)
    session = _Session([_Result(), _Result([row])])
    monkeypatch.setattr(
        aggregation, "_load_aggregates", AsyncMock(return_value={8: aggregation._empty_aggregate()})
    )
    changes_mock = AsyncMock(return_value=batch)
    monkeypatch.setattr(stats_history, "apply_changes", changes_mock)

    result = await aggregation.recompute_game_stats(
        session, [8, 8, None], reason="update", stream_id=19, stream_session_id=20
    )

    assert result is batch
    assert row.duration_minutes == 0
    assert row.streams_count == 0
    assert row.last_change_batch_id == 22
    assert row.synced_at is not None
    assert row.runtime_synced_at is not None
    changes_mock.assert_awaited_once()
    assert changes_mock.await_args.kwargs["meta"] == {"game_ids": [8]}
    assert session.flush_calls == 1


@pytest.mark.asyncio
async def test_recompute_game_stats_twitchtracker_does_not_mark_runtime_sync(
    monkeypatch,
):
    row = _stats_row()
    session = _Session([_Result(), _Result([row])])
    monkeypatch.setattr(
        aggregation, "_load_aggregates", AsyncMock(return_value={8: aggregation._empty_aggregate()})
    )
    monkeypatch.setattr(stats_history, "apply_changes", AsyncMock(return_value=None))

    await aggregation.recompute_game_stats(session, [8], source=stats_history.SOURCE_TWITCHTRACKER)

    assert row.synced_at is not None
    assert row.runtime_synced_at is None
    assert row.last_change_batch_id is None


@pytest.mark.asyncio
async def test_recompute_game_stats_ignores_ids_without_stats_rows(monkeypatch):
    session = _Session([_Result(), _Result([])])
    monkeypatch.setattr(aggregation, "_load_aggregates", AsyncMock(return_value={}))
    apply_changes = AsyncMock(return_value=None)
    monkeypatch.setattr(stats_history, "apply_changes", apply_changes)

    result = await aggregation.recompute_game_stats(session, [8])

    assert result is None
    apply_changes.assert_awaited_once()
    assert apply_changes.await_args.args[1] == []


@pytest.mark.asyncio
async def test_stream_game_ids_returns_non_null_integer_ids():
    session = _Session([_Result([(2,), (None,), ("5",)])])

    assert await aggregation.stream_game_ids(session, 11) == [2, 5]


@pytest.mark.asyncio
async def test_recompute_stream_game_stats_forwards_ids_and_context(monkeypatch):
    monkeypatch.setattr(aggregation, "stream_game_ids", AsyncMock(return_value=[3, 5]))
    recompute = AsyncMock(return_value="batch")
    monkeypatch.setattr(aggregation, "recompute_game_stats", recompute)
    session = object()

    result = await aggregation.recompute_stream_game_stats(
        session, stream_id=12, stream_session_id=13, source="manual", reason="fix"
    )

    assert result == "batch"
    recompute.assert_awaited_once_with(
        session,
        [3, 5],
        source="manual",
        reason="fix",
        stream_id=12,
        stream_session_id=13,
    )


@pytest.mark.asyncio
async def test_reconcile_game_stats_filters_null_ids_and_uses_defaults(monkeypatch):
    session = _Session([_Result([(None,), (4,), (9,)])])
    recompute = AsyncMock(return_value="batch")
    monkeypatch.setattr(aggregation, "recompute_game_stats", recompute)

    result = await aggregation.reconcile_game_stats(session)

    assert result == "batch"
    recompute.assert_awaited_once_with(
        session,
        [4, 9],
        source=stats_history.SOURCE_RUNTIME,
        reason="reconcile_all",
    )


@pytest.mark.asyncio
async def test_find_stats_drift_maps_rows_to_dicts():
    rows = [(4, 100, 120, 2, 3), (9, None, 0, 0, 0)]
    session = _Session([_Result(rows)])

    assert await aggregation.find_stats_drift(session) == [
        {
            "game_id": 4,
            "stored_duration": 100,
            "computed_duration": 120,
            "stored_streams": 2,
            "computed_streams": 3,
        },
        {
            "game_id": 9,
            "stored_duration": None,
            "computed_duration": 0,
            "stored_streams": 0,
            "computed_streams": 0,
        },
    ]


def test_unknown_duration_without_stored_value_falls_back_to_known_duration():
    target = aggregation.build_target_values(
        _stats_row(duration_minutes=None),
        {
            **aggregation._empty_aggregate(),
            "duration_minutes": 45,
            "duration_unknown_rows": 1,
        },
    )

    assert target["duration_minutes"] == 45


def test_unknown_peak_with_no_computed_peak_preserves_stored_value():
    target = aggregation.build_target_values(
        _stats_row(max_viewers=900),
        {**aggregation._empty_aggregate(), "peak_unknown_rows": 1},
    )

    assert target["max_viewers"] == 900


def test_complete_viewer_average_rounds_weighted_result():
    target = aggregation.build_target_values(
        _stats_row(),
        {
            **aggregation._empty_aggregate(),
            "viewer_duration_minutes": 8,
            "weighted_viewer_sum": 20,
        },
    )

    assert target["avg_viewers"] == 2


def test_complete_follower_rate_rounds_to_two_decimal_places():
    target = aggregation.build_target_values(
        _stats_row(),
        {
            **aggregation._empty_aggregate(),
            "follower_duration_minutes": 90,
            "followers_gained": 1,
        },
    )

    assert target["followers_per_hour"] == 0.67
