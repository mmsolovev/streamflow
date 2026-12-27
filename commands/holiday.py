from twitchio.ext import commands

from utils.args import split_command_args
from utils.cooldowns import check_cooldown
from utils.delays import human_delay, with_reply_delay
from services.command_registry import register_command

from services.holiday_service import (
    get_today_key,
    get_random_today,
    get_all_today_names,
    get_by_index,
    get_holidays_by_date,
    search_holiday,
)


def setup(bot):

    register_command(
        "праздник",
        "!праздник [все/номер/поиск/дата] — найти праздник или список на дату",
        "all"
    )

    @commands.command(name="праздник")
    async def holiday_command(ctx):
        if not check_cooldown(ctx, "праздник", 5):
            return

        args = split_command_args(ctx.message.text)

        # 🔹 без аргументов → случайный
        if not args:
            holiday = await with_reply_delay(get_random_today(), human_delay)

            if not holiday:
                await ctx.send("Сегодня праздников не найдено")
                return

            await ctx.send(
                f"Сегодня: {holiday['name']} | {holiday['desc']}"
            )
            return

        arg1 = args[0].lower()
        arg1 = arg1.replace(".", "-").replace("/", "-")

        # 🔹 все
        if arg1 == "все":
            names = await with_reply_delay(get_all_today_names(), human_delay)

            if not names:
                await ctx.send("Сегодня праздников не найдено")
                return

            await ctx.send("Сегодня: " + " | ".join(names))
            return

        # 🔹 дата
        if "-" in arg1:
            holidays = await with_reply_delay(get_holidays_by_date(arg1), human_delay)

            if not holidays:
                await ctx.send("Не найдено праздников на эту дату")
                return

            # дата + номер
            if len(args) > 1 and args[1].isdigit():
                idx = int(args[1]) - 1
                holiday = await get_by_index(arg1, idx)

                if not holiday:
                    await ctx.send("Нет такого номера damn")
                    return

                await ctx.send(
                    f"{arg1}: {holiday['name']} | {holiday['desc']}"
                )
                return

            # просто дата
            names = [h["name"] for h in holidays]
            await ctx.send(f"{arg1}: " + " | ".join(names))
            return

        # 🔹 номер (сегодня)
        if arg1.isdigit():
            idx = int(arg1) - 1
            today = get_today_key()

            holiday = await with_reply_delay(get_by_index(today, idx), human_delay)

            if not holiday:
                await ctx.send("Нет такого номера damn")
                return

            await ctx.send(
                f"Сегодня: {holiday['name']} | {holiday['desc']}"
            )
            return

        # 🔹 поиск
        results = await with_reply_delay(search_holiday(arg1), human_delay)

        if not results:
            await ctx.send("Ничего не найдено damn")
            return

        formatted = [
            f"{r['date']} {r['name']}"
            for r in results
        ]

        await ctx.send("Найдено: " + " | ".join(formatted))

    bot.add_command(holiday_command)
