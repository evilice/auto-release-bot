import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from auto_release.core import Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

dp = Dispatcher()


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "auto-release bot (скелет M0).\n"
        "Команды: /status — текущий релиз.\n"
        "Подтверждение релизов появится в M2."
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    await message.answer("Активных релизов нет (скелет M0, state machine подключается в M2).")


async def run() -> None:
    settings = Settings()
    if not settings.telegram_bot_token:
        log.error("TELEGRAM_BOT_TOKEN не задан — создайте бота через BotFather и заполните .env")
        return
    bot = Bot(token=settings.telegram_bot_token)
    log.info("бот запущен (long polling)")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())
