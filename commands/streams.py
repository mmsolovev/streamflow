from twitchio.ext import commands

from services.command_registry import register_command
from services.streams_service import build_stream_response, build_streams_help_message
from utils.args import clean_text
from utils.cooldowns import check_cooldown
from utils.delays import human_delay, with_reply_delay


def setup(bot):

    register_command(
        "стримы",
        "!стримы [ДД.ММ.ГГ] — информация о стриме за выбранную дату",
        "all",
        aliases=["стрим"],
    )

    @commands.command(name="стримы", aliases=("стрим",))
    async def streams_command(ctx, *, date_query: str | None = None):
        if not check_cooldown(ctx, "стримы", 5):
            return

        date_query = clean_text(date_query)

        if not date_query:
            await human_delay()
            await ctx.send(build_streams_help_message())
            return

        await ctx.send(await with_reply_delay(build_stream_response(date_query), human_delay))

    bot.add_command(streams_command)
