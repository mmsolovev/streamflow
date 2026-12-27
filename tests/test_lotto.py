from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.deps import get_current_actor, get_session
from backend.routers.lotto import router
from commands import lotto
from services.authz_service import Actor, Capability, Restrictions, Role
from services.lotto_service import winning_cells


@pytest.mark.parametrize("start", range(5))
def test_every_horizontal_window(start):
    numbers = [17, 99, 2, 34, 1, 89, 22, 7]
    assert winning_cells(numbers, set(numbers[start:start+4])) == list(range(start, start+4))
    assert not winning_cells(numbers, {17, 99, 22, 7})
    assert not winning_cells(numbers, {17, 99, 2, 1})


@pytest.mark.parametrize("role", list(Role))
def test_lotto_host(role):
    assert Actor(1, role).can(Capability.HOST_LOTTO) == (role in (Role.STREAMER, Role.OWNER))


@pytest.mark.parametrize("path,body", [
    ("", {"action": "open", "round_id": None, "turn": 0}),
    ("/vip", {"ticket_id": 1, "days": 7}),
])
def test_no_service_banned_writes(path, body):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_actor] = lambda: Actor(
        1, Role.STREAMER, Restrictions(service_banned=True)
    )
    with TestClient(app) as client:
        assert client.post("/interactive/lotto" + path, json=body).status_code == 403


async def test_command_channel_and_arguments(monkeypatch):
    bot = Mock()
    lotto.setup(bot)
    command = bot.add_command.call_args.args[0]
    monkeypatch.setattr(lotto.settings, "TWITCH_PRIMARY_CHANNEL", "tabula")
    register = AsyncMock()
    monkeypatch.setattr(lotto, "register", register)
    ctx = SimpleNamespace(channel=SimpleNamespace(name="other"),
                          author=SimpleNamespace(id="45", display_name="Player"))
    await command.callback(ctx)
    ctx.channel.name = "Tabula"
    await command.callback(ctx, extra="foo")
    register.assert_not_awaited()
    await command.callback(ctx)
    assert register.await_args.args[1:] == ("45", "Player")
