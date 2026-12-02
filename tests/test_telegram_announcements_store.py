from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from telegram import announcements, post_edit_store


class FakeResult:
    def __init__(self, *, scalar=None, rows=()):
        self.scalar = scalar
        self.rows = list(rows)

    def scalar_one(self):
        return self.scalar

    def scalar_one_or_none(self):
        return self.scalar

    def scalars(self):
        return self

    def scalars(self):
        return self

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.added = []
        self.flushed = False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)

    async def get(self, _model, _key):
        return None

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        self.flushed = True


def test_link_url_json_helpers_are_loss_tolerant_and_deduplicate_only_on_load():
    assert announcements.dump_link_urls(None) is None
    assert announcements.dump_link_urls(["", None, "  "]) is None
    raw_urls = announcements.dump_link_urls([" https://twitch.tv/a ", "https://twitch.tv/a"])
    assert json.loads(raw_urls) == ["https://twitch.tv/a", "https://twitch.tv/a"]
    assert announcements.load_link_urls(None) == []
    assert announcements.load_link_urls("{bad json") == []
    assert announcements.load_link_urls('"not a list"') == []
    assert announcements.load_link_urls(raw_urls) == ["https://twitch.tv/a", "https://twitch.tv/a"]


def test_entity_serialization_handles_dict_models_and_invalid_values():
    class ModelEntity:
        def model_dump(self, *, exclude_none):
            assert exclude_none is True
            return {"type": "bold", "offset": 1}

    assert announcements.entity_to_dict({"type": "url"}) == {"type": "url"}
    assert announcements.entity_to_dict(ModelEntity()) == {"type": "bold", "offset": 1}
    assert announcements.entity_to_dict(SimpleNamespace(type="url", extra=None, _private=1)) == {
        "type": "url"
    }
    assert announcements.dump_entities([{}, {"type": "url"}]) == '[{"type": "url"}]'
    assert announcements.dump_entities([]) is None
    assert announcements.load_entities(None) == []
    assert announcements.load_entities("not json") == []
    assert announcements.load_entities('{"type":"url"}') == []
    assert announcements.load_entities('[{"type":"url"}, 3]') == [{"type": "url"}]


def test_to_naive_utc_converts_aware_datetimes_and_keeps_naive_values():
    aware = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
    naive = datetime(2026, 12, 1, 15)

    assert announcements.to_naive_utc(aware) == naive
    assert announcements.to_naive_utc(naive) is naive
    assert announcements.to_naive_utc(None) is None


def test_snapshot_and_original_select_text_or_caption_fields():
    text_post = SimpleNamespace(
        media_kind=None,
        text_snapshot="text",
        caption_snapshot="caption",
        text_entities_snapshot='[{"type":"bold"}]',
        caption_entities_snapshot=None,
        original_text="original text",
        original_caption="original caption",
        original_entities='[{"type":"url"}]',
    )
    media_post = SimpleNamespace(**{**vars(text_post), "media_kind": "photo"})

    assert announcements.snapshot_of(text_post) == ("text", [{"type": "bold"}])
    assert announcements.snapshot_of(media_post) == ("caption", [])
    assert announcements.original_of(text_post) == ("original text", [{"type": "url"}])
    assert announcements.original_of(media_post) == ("original caption", [{"type": "url"}])


@pytest.mark.asyncio
async def test_record_post_upserts_snapshots_and_routes_entities_to_text_or_caption():
    session = FakeSession([FakeResult(scalar=42)])
    result = await announcements.record_post(
        session,
        chat_id=-1001,
        message_id=77,
        posted_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
        media_kind="photo",
        media_group_id="group",
        is_forward=True,
        text=None,
        caption="Запись",
        entities=[{"type": "text_link", "url": "https://twitch.tv/channel"}],
        link_urls=["https://twitch.tv/channel"],
    )

    assert result == 42
    statement = session.statements[0]
    sql = str(statement.compile())
    params = statement.compile().params
    assert "ON CONFLICT" in sql.upper()
    assert params["chat_id"] == -1001
    assert params["message_id"] == 77
    assert params["status"] == "observed"
    assert params["text_entities_snapshot"] is None
    assert params["caption_entities_snapshot"] == (
        '[{"type": "text_link", "url": "https://twitch.tv/channel"}]'
    )


@pytest.mark.asyncio
async def test_recent_post_queries_map_rows_and_optional_end_bound():
    rows = [SimpleNamespace(id=1), SimpleNamespace(id=2)]
    session = FakeSession([FakeResult(rows=rows), FakeResult(rows=[20, 21])])
    since = datetime(2026, 1, 1)

    assert await announcements.recent_posts(
        session,
        chat_id=-100,
        posted_after=since,
        posted_before=since,
    ) == rows
    assert await announcements.recent_bound_ids(
        session,
        chat_id=-100,
        posted_after=since,
    ) == {20, 21}
    assert "telegram_announcements.posted_at <=" in str(session.statements[0])


@pytest.mark.asyncio
async def test_announcement_updates_write_echo_or_manual_skip_state():
    session = FakeSession([FakeResult(), FakeResult()])

    await announcements.mark_edited(session, announcement_id=3, text="bot text")
    await announcements.mark_skipped(session, announcement_id=3, reason="manual_edit")

    first_params = session.statements[0].compile().params
    second_params = session.statements[1].compile().params
    assert first_params["status"] == "edited"
    assert first_params["edited_text"] == "bot text"
    assert first_params["manually_edited"] is False
    assert second_params["status"] == "skipped"
    assert second_params["manually_edited"] is True


@pytest.mark.asyncio
async def test_touch_snapshots_only_overwrites_optional_values_when_supplied():
    session = FakeSession([FakeResult(), FakeResult()])

    await announcements.touch_snapshots(
        session,
        announcement_id=1,
        text="updated text",
        caption=None,
    )
    await announcements.touch_snapshots(
        session,
        announcement_id=1,
        text=None,
        caption="caption",
        entities=[{"type": "bold"}],
        link_urls=["https://example.test"],
        media_kind="photo",
        media_group_id="media",
    )

    first_values = session.statements[0].compile().params
    second_values = session.statements[1].compile().params
    assert first_values["text_snapshot"] == "updated text"
    assert first_values["caption_snapshot"] is None
    assert "link_urls" not in first_values
    assert second_values["caption_entities_snapshot"] == '[{"type": "bold"}]'
    assert second_values["link_urls"] == '["https://example.test"]'
    assert second_values["media_kind"] == "photo"
    assert second_values["media_group_id"] == "media"


@pytest.mark.asyncio
async def test_post_edit_store_creates_default_settings_and_reschedules_waiting_jobs():
    jobs = [
        SimpleNamespace(
            announcement_id=1,
            status="waiting",
            stream_ended_at=datetime(2026, 1, 1, 1),
            stream_started_at=datetime(2026, 1, 1, 0),
            check_at=None,
            updated_at=None,
        ),
        SimpleNamespace(
            announcement_id=1,
            status="waiting",
            stream_ended_at=None,
            stream_started_at=datetime(2026, 1, 1, 1),
            check_at=None,
            updated_at=None,
        ),
    ]
    session = FakeSession([FakeResult(rows=jobs)])

    settings = await post_edit_store.get_settings(session)
    await post_edit_store.reschedule_waiting(session, 600)

    assert settings.id == post_edit_store.SETTINGS_ID
    assert settings.delay_seconds == 660
    assert session.added == [settings]
    assert session.flushed
    assert all(job.check_at is not None and job.updated_at is not None for job in jobs)
    assert session.statements[0].whereclause is not None
