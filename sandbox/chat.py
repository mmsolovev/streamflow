"""Single local channel. No Twitch client, tokens or message transports."""
import asyncio
from collections import deque
from datetime import UTC, datetime
import logging
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from twitchio.ext.commands.view import StringView

from backend.deps import CurrentUserDep, current_user_login
from core.registry import load_commands
from database.db import AsyncSessionLocal
from services import runtime
from services.authz_service import load_restrictions
from services.chat_log_service import build_command_event, build_message_event, flush_events
from services.command_registry import get_command
from services.command_usage_service import ensure_bot_commands
from utils.censor import sanitize_outgoing_message

logger = logging.getLogger(__name__)


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=500)
    reply_to: str | None = Field(default=None, max_length=32)


async def local_gpt(question):
    return f"Локальный ответ на вопрос «{question}». Внешняя модель отключена."


async def local_bans(user_id, twitch_user_id, *, force=False):
    async with AsyncSessionLocal() as db:
        return await load_restrictions(db, user_id)


async def local_hltb(game):
    from services import hltb_service

    if not game:
        from commands.time_runtime import _load_active_session
        active = await _load_active_session()
        game = (active or {}).get("category_name")
        if not game:
            return "Стрим не запущен. Укажите название игры."
    row = await hltb_service._find_game(hltb_service.clean_user_query(game))
    if row and row.hltb_metadata:
        result = hltb_service._build_message(row.name, row.hltb_metadata)
        if result:
            return result
    return "В локальной базе нет данных о прохождении этой игры."


class LocalChat:
    def __init__(self):
        self.commands = {}
        self.history = deque(maxlen=200)
        self.running = 0
        load_commands(self)

    def add_command(self, command):
        for name in (command.name, *command.aliases):
            self.commands[name.casefold()] = command

    async def global_guard(self, context):
        return True

    async def before_invoke(self, context):
        pass

    def dispatch(self, event, *, payload):
        if event == "command_error":
            exc = getattr(payload.exception, "original", payload.exception)
            logger.error("Local command failed", exc_info=exc)
            self.note(f"Ошибка команды ({type(exc).__name__}). Подробности в терминале.")

    def append(self, kind, name, text, parent=None):
        entry = dict(id=uuid4().hex, kind=kind, name=name, text=text,
                     time=datetime.now(UTC).isoformat(), reply_to=parent)
        self.history.append(entry)
        return entry

    def note(self, text):
        self.append("system", "Sandbox", text)

    async def submit(self, user, body):
        login, display = current_user_login(user)
        author = SimpleNamespace(id=user.twitch_user_id, name=login, display_name=display, moderator=False)
        channel = SimpleNamespace(name="sandboxstreamer", id="990000002")
        parent = None
        if body.reply_to:
            original = next((item for item in self.history
                             if item["id"] == body.reply_to and item["kind"] != "system"), None)
            if not original:
                raise HTTPException(409, "Исходного сообщения уже нет в чате")
            parent = SimpleNamespace(parent_message_id=original["id"], parent_message_body=original["text"],
                                     parent_user=SimpleNamespace(display_name=original["name"]))

        entry = self.append("user", display, body.text, body.reply_to)
        message = SimpleNamespace(chatter=author, broadcaster=channel, id=entry["id"], text=body.text,
                                  timestamp=datetime.fromisoformat(entry["time"]), reply=parent)
        is_command = body.text.startswith("!")
        head, *rest = body.text.split(maxsplit=1)
        invoked = head[1:].casefold()
        if not runtime.BOT_ENABLED and not (is_command and invoked == "старт"):
            self.note("Бот выключен. Для включения используйте !старт с правами администратора.")
            return

        await flush_events([build_message_event(message, is_command=is_command)])
        if not is_command:
            return
        command = self.commands.get(invoked)
        if not command:
            self.note("Неизвестная команда. Список доступен по !команды.")
            return

        answered = False

        async def send(text, *, reply_to=None):
            nonlocal answered
            answered = True
            self.append("bot", "Бот", sanitize_outgoing_message(text), reply_to)

        async def reply(text):
            await send(text, reply_to=entry["id"])

        ctx = SimpleNamespace(
            bot=self, author=author, chatter=author, channel=channel, message=message,
            command=command, invoked_with=invoked, send=send, reply=reply,
            _view=StringView(rest[0] if rest else ""), error_dispatched=False,
        )
        await command.invoke(ctx)
        if not ctx.error_dispatched:
            await flush_events([build_command_event(ctx)])
            if not answered:
                self.note("Нет отдельного ответа. Возможные причины — права, кулдаун или объединение сообщений.")

    def mount(self, app):
        app.state.local_chat = self

        @app.get("/api/sandbox/chat")
        async def feed(after: str | None = None):
            items = list(self.history)
            if after:
                for i, item in enumerate(items):
                    if item["id"] == after:
                        items = items[i + 1:]
                        break
            return {"items": items, "enabled": runtime.BOT_ENABLED, "pending": self.running}

        @app.get("/api/sandbox/chat/commands")
        async def commands():
            return [{"name": name, "aliases": list(cmd.aliases),
                     "description": (get_command(name) or {}).get("description", "")}
                    for name, cmd in self.commands.items() if name == cmd.name]

        @app.post("/api/sandbox/chat")
        async def post(body: ChatInput, user: CurrentUserDep):
            if self.running >= 8:
                raise HTTPException(429, "Чат занят. Попробуйте позже.")
            self.running += 1
            try:
                async with asyncio.timeout(25):
                    await self.submit(user, body)
            except TimeoutError:
                self.note("Обработчик не завершился за 25 секунд.")
            finally:
                self.running -= 1
            return {"ok": True}


async def prepare_chat(app, sources):
    for module, name, provider in sources.bindings():
        setattr(module, name, provider)
    chat = LocalChat()
    chat.mount(app)
    async with AsyncSessionLocal() as db:
        await ensure_bot_commands(db)
    return chat
