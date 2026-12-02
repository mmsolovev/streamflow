"""Visibility rules for the public command catalog."""

from services.authz_service import Actor, Role
from backend.repositories.bot_commands import _allowed_levels, _can_view_level


def test_anonymous_and_user_only_see_public_commands():
    assert _allowed_levels(None) == ("user",)
    assert _can_view_level("user", None)
    assert not _can_view_level("editor", None)
    assert not _can_view_level("admin", None)


def test_editor_can_see_public_and_editor_commands_but_not_admin_commands():
    editor = Actor(user_id=2, role=Role.EDITOR)
    assert _allowed_levels(editor) == ("user", "editor")
    assert _can_view_level("user", editor)
    assert _can_view_level("editor", editor)
    assert not _can_view_level("admin", editor)


def test_admin_can_see_every_access_level():
    admin = Actor(user_id=1, role=Role.ADMIN)
    assert _allowed_levels(admin) == ("user", "editor", "admin")
    assert _can_view_level("admin", admin)
