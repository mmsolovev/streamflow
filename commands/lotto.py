from twitchio.ext import commands

from config import settings
from database.db import AsyncSessionLocal
from services.authz_service import project_write_blocked
from services.command_registry import register_command
from services.lotto_service import register


def setup(bot):
    register_command("лото", "!лото — получить билет во время регистрации на сайте Tabula", "all")

    @commands.command(name="лото")
    async def lotto(ctx, *, extra: str = ""):
        primary_channel = settings.TWITCH_PRIMARY_CHANNEL
        if not primary_channel or extra.strip() or ctx.channel.name.casefold() != primary_channel.casefold():
            return
        if project_write_blocked(ctx.author.id):
            return
        async with AsyncSessionLocal() as session:
            await register(session, str(ctx.author.id), ctx.author.display_name or ctx.author.name)

    bot.add_command(lotto)
