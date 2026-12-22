"""الأوامر اللي تطلع بزر القائمة يم مكان الكتابة. الكادر يطلعله «إضافة» وياها."""

import contextlib

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeChat

from bot.config import config
from bot.database import db

STUDENT = [
    BotCommand(command="menu", description="القائمة الرئيسية"),
    BotCommand(command="lectures", description="المحاضرات"),
    BotCommand(command="exams", description="الامتحانات"),
    BotCommand(command="session", description="سشن جماعي"),
    BotCommand(command="timer", description="سشن لوحدي"),
    BotCommand(command="tasks", description="مهامي"),
    BotCommand(command="cancel", description="إلغاء اللي دا تسويه"),
]
IN_GROUPS = [
    BotCommand(command="session", description="📚 سشن دراسي للكروب"),
    BotCommand(command="quiz", description="🧠 مسابقة أسئلة بالكروب"),
    BotCommand(command="top", description="🏆 توب الكروب"),
]
STAFF = [BotCommand(command="add", description="➕ إضافة محاضرات وأسئلة"), *STUDENT]


async def for_person(bot: Bot, user_id: int, staff: bool) -> None:
    scope = BotCommandScopeChat(chat_id=user_id)
    with contextlib.suppress(TelegramAPIError):  # بعده ما فتح البوت
        if staff:
            await bot.set_my_commands(STAFF, scope=scope)
        else:
            await bot.delete_my_commands(scope=scope)


async def for_everyone(bot: Bot) -> None:
    await bot.set_my_commands(STUDENT)
    await bot.set_my_commands(IN_GROUPS, scope=BotCommandScopeAllGroupChats())
    for user_id in {config.founder_id, *(row["user_id"] for row in await db.all("SELECT user_id FROM staff"))}:
        await for_person(bot, user_id, staff=True)
