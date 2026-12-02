from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import app
from backend.deps import get_current_user, get_session
from backend.routers import telegram_post_edit as post_edit_router
from backend.schemas.telegram_post_edit import PostEditSettingsPatch, RunActionIn, SetTargetIn
from services.authz_service import Role


class FakeSession:
    def __init__(self):
        self.committed = False

    async def commit(self):
        self.committed = True


def _settings_row(**overrides):
    values = {
        "enabled": True,
        "delay_seconds": 60,
        "header": "Header",
        "item": "{{link}}",
        "separator": "\n",
        "footer": "",
        "link_label": "Twitch",
        "updated_at": None,
        "updated_by_user_id": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.asyncio
async def test_update_settings_rejects_invalid_template_without_commit(monkeypatch):
    session = FakeSession()
    row = _settings_row()
    monkeypatch.setattr(
        post_edit_router.repo, "get_settings", AsyncMock(return_value=row)
    )
    template = object()
    monkeypatch.setattr(
        post_edit_router.post_edit_store, "template_from_settings", lambda _row: template
    )
    monkeypatch.setattr(
        post_edit_router.post_edit,
        "validate_template",
        lambda value: ["Неизвестные токены: {{title}}"] if value is template else [],
    )

    with pytest.raises(HTTPException) as exc_info:
        await post_edit_router.update_settings(
            PostEditSettingsPatch(item="{{link}} {{title}}"),
            session,
            SimpleNamespace(id=5),
        )

    assert exc_info.value.status_code == 422
    assert "Неизвестные токены" in exc_info.value.detail
    assert session.committed is False


@pytest.mark.asyncio
async def test_update_settings_persists_valid_template_and_reschedules_delay(
    monkeypatch,
):
    session = FakeSession()
    row = _settings_row()
    monkeypatch.setattr(
        post_edit_router.repo, "get_settings", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(
        post_edit_router.post_edit_store,
        "template_from_settings",
        lambda _row: object(),
    )
    monkeypatch.setattr(post_edit_router.post_edit, "validate_template", lambda _template: [])
    reschedule = AsyncMock()
    monkeypatch.setattr(post_edit_router.post_edit_store, "reschedule_waiting", reschedule)

    result = await post_edit_router.update_settings(
        PostEditSettingsPatch(delay_seconds=120, header="Updated"),
        session,
        SimpleNamespace(id=9),
    )

    assert result.delay_seconds == 120
    assert result.header == "Updated"
    assert row.updated_by_user_id == 9
    assert row.updated_at is not None
    reschedule.assert_awaited_once_with(session, 120)
    assert session.committed is True


@pytest.mark.asyncio
async def test_update_settings_does_not_reschedule_when_delay_is_omitted(monkeypatch):
    session = FakeSession()
    row = _settings_row()
    monkeypatch.setattr(
        post_edit_router.repo, "get_settings", AsyncMock(return_value=row)
    )
    monkeypatch.setattr(
        post_edit_router.post_edit_store,
        "template_from_settings",
        lambda _row: object(),
    )
    monkeypatch.setattr(post_edit_router.post_edit, "validate_template", lambda _template: [])
    reschedule = AsyncMock()
    monkeypatch.setattr(post_edit_router.post_edit_store, "reschedule_waiting", reschedule)

    await post_edit_router.update_settings(
        PostEditSettingsPatch(header="Updated"),
        session,
        SimpleNamespace(id=9),
    )

    reschedule.assert_not_awaited()
    assert session.committed is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("delay_seconds", -1),
        ("delay_seconds", 86401),
        ("header", "x" * 1001),
        ("item", "x" * 1001),
        ("separator", "x" * 201),
        ("footer", "x" * 1001),
        ("link_label", "x" * 201),
    ],
)
def test_settings_patch_schema_rejects_out_of_range_values(field, value):
    with pytest.raises(ValueError):
        PostEditSettingsPatch(**{field: value})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoint",
    [
        post_edit_router.publish_now,
        post_edit_router.undo,
        post_edit_router.restore_original,
        post_edit_router.check_vod,
    ],
)
async def test_run_actions_return_404_for_missing_run(monkeypatch, endpoint):
    monkeypatch.setattr(
        post_edit_router.repo, "get_run", AsyncMock(return_value=None)
    )

    with pytest.raises(HTTPException) as exc_info:
        await endpoint(RunActionIn(run_id=404), object(), None)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_set_target_returns_404_for_missing_run(monkeypatch):
    monkeypatch.setattr(
        post_edit_router.repo, "get_run", AsyncMock(return_value=None)
    )

    with pytest.raises(HTTPException) as exc_info:
        await post_edit_router.set_target(
            SetTargetIn(run_id=404, announcement_id=3), object(), None
        )

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_set_target_returns_404_for_missing_announcement(monkeypatch):
    run = SimpleNamespace(status="waiting", announcement_id=None)
    monkeypatch.setattr(
        post_edit_router.repo,
        "get_run",
        AsyncMock(return_value=(run, None, None)),
    )
    monkeypatch.setattr(
        post_edit_router.repo, "get_announcement", AsyncMock(return_value=None)
    )

    with pytest.raises(HTTPException) as exc_info:
        await post_edit_router.set_target(
            SetTargetIn(run_id=1, announcement_id=404), object(), None
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Пост не найден."


@pytest.fixture
def unauthorized_editor_client():
    async def session_dep():
        yield FakeSession()

    original_overrides = app.dependency_overrides.copy()
    regular_user = SimpleNamespace(
        id=33,
        role=Role.USER.value,
        twitch_user_id="123",
        current_profile=SimpleNamespace(login="viewer", display_name="Viewer"),
    )
    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_current_user] = lambda: regular_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)


def test_post_stream_write_route_forbids_user_without_edit_tables(
    unauthorized_editor_client,
):
    response = unauthorized_editor_client.patch(
        "/api/v1/admin/telegram/post-stream/settings",
        json={"header": "New header"},
    )

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "forbidden"
