from __future__ import annotations

import importlib
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

# Override local credentials before test collection imports config.settings.
os.environ.update(
    TELEGRAM_ENABLED="false",
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_CHANNEL_ID="",
    # Integration fixtures explicitly bind their own disposable PostgreSQL.
    DATABASE_URL="postgresql+asyncpg://tests:tests@127.0.0.1:1/tests",
)


@pytest.fixture(autouse=True, scope="session")
def block_telegram_transport():
    """No real aiogram requests, even if a test explicitly enables the service."""
    from aiogram.client.session.aiohttp import AiohttpSession

    async def blocked(*args, **kwargs):
        pytest.fail("Telegram transport is disabled in tests. Inject a fake bot.")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(AiohttpSession, "make_request", blocked)
        patch.setattr(AiohttpSession, "create_session", blocked)
        yield


@pytest.fixture
def make_ctx():
    """Create a command context whose send method never reaches Twitch."""

    def factory(**overrides):
        ctx = SimpleNamespace(
            author=SimpleNamespace(
                id="123",
                name="tester",
                display_name="Tester",
                moderator=False,
            ),
            channel=SimpleNamespace(name="test-channel"),
            message=SimpleNamespace(text=""),
            bot=SimpleNamespace(),
            send=AsyncMock(),
        )
        for key, value in overrides.items():
            setattr(ctx, key, value)
        return ctx

    return factory


@pytest.fixture
def command_harness(monkeypatch):
    """Load a command module with registration redirected away from the DB."""

    def load(module_name: str):
        module = importlib.import_module(f"commands.{module_name}")
        monkeypatch.setattr(module, "register_command", Mock())

        class FakeBot:
            def __init__(self):
                self.commands = {}

            def add_command(self, command):
                self.commands[command.name] = command

        bot = FakeBot()
        module.setup(bot)
        return module, bot.commands

    return load


@pytest.fixture
def load_commands(command_harness):
    """Alias matching the command test plan's shared loader helper."""
    return command_harness


async def invoke(commands, name: str, ctx, *args, **kwargs):
    """Invoke the registered callback directly, bypassing Twitch's parser."""
    return await commands[name].callback(ctx, *args, **kwargs)
