from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock

import pytest
from telegram import service as service_module
from telegram.service import TelegramService
from telegram.vod_service import VodLookupError


class FakeResult:
    def __init__(self, *, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.added = []
        self.commits = 0
        self.get_result = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results, FakeResult())

    async def commit(self):
        self.commits += 1

    async def get(self, _model, _key):
        return self.get_result

    def add(self, value):
        self.added.append(value)


def _job(**overrides):
    values = {
        "id": 7,
        "stream_id": "broadcast",
        "stream_db_id": None,
        "stream_started_at": datetime(2026, 12, 1, 20),
        "stream_ended_at": datetime(2026, 12, 1, 21),
        "announcement_id": 5,
        "recording_id": None,
        "attempts": 0,
        "status": "waiting",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _service():
    service = TelegramService(enabled=True, token="dummy", channel_id=-100123)
    service.bot = SimpleNamespace(
        edit_message_caption=AsyncMock(),
        edit_message_text=AsyncMock(),
        session=None,
    )
    service._http = object()
    return service


@pytest.mark.asyncio
async def test_stream_end_and_start_ignore_disabled_or_incomplete_sessions(monkeypatch):
    service = _service()
    service.enabled = False
    session_factory = Mock()
    monkeypatch.setattr(service_module, "AsyncSessionLocal", session_factory)

    await service.on_stream_ended({"stream_id": "id", "started_at": datetime(2026, 1, 1)})
    await service.on_stream_started({"stream_id": "id", "started_at": datetime(2026, 1, 1)})
    assert session_factory.call_count == 0

    service.enabled = True
    await service.on_stream_ended({"stream_id": None, "started_at": None})
    await service.on_stream_started({"stream_id": None, "started_at": None})
    assert session_factory.call_count == 0


@pytest.mark.asyncio
async def test_bind_announcement_filters_skipped_and_uses_matcher_selection(monkeypatch):
    service = _service()
    service.matcher = "channel-matcher"
    posts = [
        SimpleNamespace(
            id=1,
            message_id=10,
            posted_at=datetime(2026, 12, 1, 19, 30),
            text_snapshot="old",
            caption_snapshot=None,
            is_forward=False,
            status="skipped",
            link_urls=None,
        ),
        SimpleNamespace(
            id=2,
            message_id=11,
            posted_at=datetime(2026, 12, 1, 19, 50),
            text_snapshot="announcement",
            caption_snapshot=None,
            is_forward=False,
            status="observed",
            link_urls='["https://twitch.tv/streamer"]',
        ),
    ]
    monkeypatch.setattr(service_module.announcements, "recent_posts", AsyncMock(return_value=posts))
    monkeypatch.setattr(service_module.announcements, "recent_bound_ids", AsyncMock(return_value={99}))
    pick = Mock(return_value={"id": 2, "message_id": 11})
    monkeypatch.setattr(service_module, "pick_candidate", pick)
    service._find_rebind_candidate = AsyncMock()

    selected = await service._bind_announcement(
        object(), stream_id="new", started_at=datetime(2026, 12, 1, 20)
    )

    assert selected == 2
    candidates = pick.call_args.args[0]
    assert [candidate["id"] for candidate in candidates] == [2]
    assert candidates[0]["link_urls"] == ["https://twitch.tv/streamer"]
    assert pick.call_args.kwargs["exclude_message_ids"] == {99}
    service._find_rebind_candidate.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_due_jobs_short_circuits_disabled_and_dispatches_claimed_ids(
    monkeypatch,
):
    service = _service()
    service.enabled = False
    factory = Mock()
    monkeypatch.setattr(service_module, "AsyncSessionLocal", factory)
    await service.process_due_jobs()
    factory.assert_not_called()

    service.enabled = True
    db = FakeSession([FakeResult(rows=[_job(id=2), _job(id=4)])])
    monkeypatch.setattr(service_module, "AsyncSessionLocal", lambda: db)
    process = AsyncMock()
    service._process_job = process

    await service.process_due_jobs()

    assert [call.args[0] for call in process.await_args_list] == [2, 4]


@pytest.mark.asyncio
async def test_process_job_skips_missing_or_finished_rows(monkeypatch):
    service = _service()
    db = FakeSession()
    monkeypatch.setattr(service_module, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(service_module.vod_jobs, "get_by_id", AsyncMock(return_value=None))
    run = AsyncMock()
    service._process_job_in_session = run

    await service._process_job(1)
    assert not db.commits
    run.assert_not_awaited()

    monkeypatch.setattr(
        service_module.vod_jobs,
        "get_by_id",
        AsyncMock(return_value=_job(status="resolved")),
    )
    await service._process_job(2)
    run.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_in_session_stops_for_disabled_editing_or_missing_runtime(
    monkeypatch,
):
    service = _service()
    job = _job()
    get_settings = AsyncMock(return_value=SimpleNamespace(enabled=False))
    monkeypatch.setattr(service_module.post_edit_store, "get_settings", get_settings)
    await service._process_job_in_session(FakeSession(), job)

    get_settings.return_value = SimpleNamespace(enabled=True)
    service.bot = None
    mark_failed = AsyncMock()
    monkeypatch.setattr(service_module.vod_jobs, "mark_failed", mark_failed)
    await service._process_job_in_session(FakeSession(), job)

    mark_failed.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_marks_twitch_lookup_errors_for_retry(monkeypatch):
    service = _service()
    monkeypatch.setattr(
        service_module.post_edit_store,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace(enabled=True)),
    )
    monkeypatch.setattr(service_module.recording_service, "get_by_id", AsyncMock(return_value=None))
    monkeypatch.setattr(
        service_module,
        "fetch_vods_for_stream",
        AsyncMock(side_effect=VodLookupError("Twitch unavailable")),
    )
    mark_failed = AsyncMock(return_value=False)
    monkeypatch.setattr(service_module.vod_jobs, "mark_failed", mark_failed)

    await service._process_job_in_session(FakeSession(), _job())

    mark_failed.assert_awaited_once()
    assert mark_failed.await_args.kwargs["attempts"] == 1
    assert mark_failed.await_args.kwargs["error"] == "Twitch unavailable"


@pytest.mark.asyncio
async def test_process_job_marks_missing_vod_and_honors_no_announcement(monkeypatch):
    service = _service()
    monkeypatch.setattr(
        service_module.post_edit_store,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace(enabled=True)),
    )
    monkeypatch.setattr(service_module.recording_service, "get_by_id", AsyncMock(return_value=None))
    monkeypatch.setattr(service_module, "fetch_vods_for_stream", AsyncMock(return_value=[]))
    mark_no_vod = AsyncMock(return_value=False)
    monkeypatch.setattr(service_module.vod_jobs, "mark_no_vod", mark_no_vod)

    await service._process_job_in_session(FakeSession(), _job())
    mark_no_vod.assert_awaited_once()

    monkeypatch.setattr(
        service_module,
        "fetch_vods_for_stream",
        AsyncMock(return_value=[{"url": "vod"}]),
    )
    monkeypatch.setattr(service, "_ensure_stream_for_job", AsyncMock(return_value=10))
    recording = SimpleNamespace(id=100, url="vod")
    monkeypatch.setattr(
        service_module.recording_service, "upsert_from_vod", AsyncMock(return_value=recording)
    )
    resolved = AsyncMock()
    monkeypatch.setattr(service_module.vod_jobs, "mark_resolved", resolved)
    job = _job(announcement_id=None)
    await service._process_job_in_session(FakeSession(), job)

    resolved.assert_awaited_once_with(
        ANY,
        job_id=7,
        recording_id=100,
        stream_db_id=10,
    )


@pytest.mark.asyncio
async def test_process_job_marks_failure_when_recording_cannot_be_saved(monkeypatch):
    service = _service()
    monkeypatch.setattr(
        service_module.post_edit_store,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace(enabled=True)),
    )
    monkeypatch.setattr(service_module.recording_service, "get_by_id", AsyncMock(return_value=None))
    monkeypatch.setattr(
        service_module,
        "fetch_vods_for_stream",
        AsyncMock(return_value=[{"url": "vod"}]),
    )
    monkeypatch.setattr(service, "_ensure_stream_for_job", AsyncMock(return_value=10))
    monkeypatch.setattr(service_module.recording_service, "upsert_from_vod", AsyncMock(return_value=None))
    mark_failed = AsyncMock()
    monkeypatch.setattr(service_module.vod_jobs, "mark_failed", mark_failed)

    await service._process_job_in_session(FakeSession(), _job())

    mark_failed.assert_awaited_once()
    assert mark_failed.await_args.kwargs["error"] == "VOD has no URL"


@pytest.mark.asyncio
async def test_apply_edit_skips_manual_or_missing_announcement(monkeypatch):
    service = _service()
    monkeypatch.setattr(
        service_module.announcements, "get_by_id", AsyncMock(return_value=None)
    )
    set_error = AsyncMock()
    service._set_job_error = set_error
    session = FakeSession()
    await service._apply_edit(session, job=_job(), vod_urls=["url"])
    set_error.assert_awaited_once_with(7, "Announcement not found", session=session)

    monkeypatch.setattr(
        service_module.announcements,
        "get_by_id",
        AsyncMock(return_value=SimpleNamespace(status="skipped", manually_edited=False)),
    )
    await service._apply_edit(FakeSession(), job=_job(), vod_urls=["url"])
    assert set_error.await_count == 2
    assert set_error.await_args.args[1] == "Пост изменён вручную"


@pytest.mark.asyncio
async def test_apply_edit_marks_invalid_or_empty_template_as_job_error(monkeypatch):
    service = _service()
    announcement = SimpleNamespace(status="observed", manually_edited=False, media_kind=None)
    monkeypatch.setattr(
        service_module.announcements, "get_by_id", AsyncMock(return_value=announcement)
    )
    monkeypatch.setattr(
        service_module.post_edit_store,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace()),
    )
    monkeypatch.setattr(service_module.post_edit_store, "template_from_settings", Mock(return_value="tpl"))
    monkeypatch.setattr(
        service_module.post_edit,
        "render_post",
        Mock(side_effect=ValueError("invalid template")),
    )
    set_error = AsyncMock()
    service._set_job_error = set_error

    await service._apply_edit(FakeSession(), job=_job(), vod_urls=["url"])
    assert "Некорректный шаблон" in set_error.await_args.args[1]

    monkeypatch.setattr(
        service_module.post_edit, "render_post", Mock(return_value=("", []))
    )
    await service._apply_edit(FakeSession(), job=_job(), vod_urls=["url"])
    assert set_error.await_args.args[1] == "Шаблон дал пустой текст"


@pytest.mark.asyncio
async def test_apply_edit_success_records_echo_before_api_edit(monkeypatch):
    service = _service()
    session = FakeSession([FakeResult()])
    announcement = SimpleNamespace(
        id=5,
        status="observed",
        manually_edited=False,
        media_kind=None,
        chat_id=-100,
        message_id=77,
    )
    monkeypatch.setattr(
        service_module.announcements, "get_by_id", AsyncMock(return_value=announcement)
    )
    monkeypatch.setattr(
        service_module.post_edit_store,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace()),
    )
    monkeypatch.setattr(service_module.post_edit_store, "template_from_settings", Mock(return_value="tpl"))
    monkeypatch.setattr(
        service_module.post_edit,
        "render_post",
        Mock(return_value=("VOD link", [{"type": "text_link", "offset": 0, "length": 3, "url": "url"}])),
    )
    monkeypatch.setattr(
        service_module.announcements,
        "snapshot_of",
        Mock(return_value=("original", [])),
    )
    monkeypatch.setattr(service_module.announcements, "dump_entities", Mock(return_value='[{"type":"text_link"}]'))
    mark = AsyncMock()
    monkeypatch.setattr(service_module.announcements, "mark_edited", mark)
    finish = AsyncMock()
    service._finish_operation = finish

    await service._apply_edit(session, job=_job(), vod_urls=["url"])

    assert len(session.added) == 1
    assert session.added[0].before_text == "original"
    assert session.added[0].after_text == "VOD link"
    assert session.commits == 2
    mark.assert_awaited_once_with(session, announcement_id=5, text="VOD link")
    service.bot.edit_message_text.assert_awaited_once()
    finish.assert_awaited_once()


@pytest.mark.asyncio
async def test_finish_operation_persists_success_and_failure_states(monkeypatch):
    operation = SimpleNamespace()
    session = FakeSession([FakeResult()])
    session.get_result = operation
    monkeypatch.setattr(service_module, "AsyncSessionLocal", lambda: session)
    service = _service()

    await service._finish_operation(
        3,
        7,
        success=True,
        applied_text="done",
        applied_entities="[]",
    )

    assert operation.status == "applied"
    assert operation.applied_at is not None
    params = session.statements[-1].compile().params
    assert params["status"] == "edited"
    assert params["applied_text"] == "done"
    assert session.commits == 1

    failed_session = FakeSession([FakeResult()])
    failed_session.get_result = None
    monkeypatch.setattr(service_module, "AsyncSessionLocal", lambda: failed_session)
    await service._finish_operation(4, 8, success=False, error="Telegram error")
    failed_params = failed_session.statements[-1].compile().params
    assert failed_params["status"] == "edit_failed"
    assert failed_params["last_error"] == "Telegram error"
