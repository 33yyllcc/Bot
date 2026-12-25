"""يجمع كلشي ويشغّل البوت."""

import asyncio
import contextlib
import logging
import os
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramServerError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import CallbackQuery

from bot import backup, broadcaster, calm, channel, chats, commands, quiet, scheduler, updates, vault
from bot.config import config
from bot.database import db
from bot.handlers import build_router, telegram_groups
from bot.middlewares import Answer, FreshStep, Gate, Pace, Person, Tidy
from bot.migrate import migrate, needs_upgrade
from bot.storage import SQLiteStorage
from bot.store import store
from bot.ui import notify

log = logging.getLogger(__name__)

# العضوية: حتى نعرف أول ما طالب يشترك بقناة، أو يحظر البوت
UPDATES = ["message", "callback_query", "chat_member", "my_chat_member", "inline_query", "chosen_inline_result",
           "poll_answer"]


AT_ONCE = 1000  # ضغطات تنخدم بنفس اللحظة. الباقي ينتظر دوره عند تليگرام، فالذاكرة ما تنفجر بعد انقطاع


def setup_logs() -> None:
    folder = config.data_dir / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(),
                  RotatingFileHandler(folder / "bot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")],
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def open_data() -> None:
    config.data_dir.mkdir(parents=True, exist_ok=True)
    store.open(config.data_dir / backup.SETTINGS)
    await db.open(config.data_dir)
    if await needs_upgrade():
        copy = await backup.make("before-upgrade", password="")
        log.info("نسخة من البيانات القديمة قبل التحويل: %s", copy)
    await migrate()


def build_bot(**extra) -> Bot:
    bot = Bot(config.bot_token,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True), **extra)
    bot.session.middleware(calm.Calm())
    bot.session.middleware(quiet.Seen())
    return bot


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=SQLiteStorage(), events_isolation=SimpleEventIsolation())
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(_by_place)
        observer.outer_middleware(Pace())
        if observer is dp.callback_query:
            observer.outer_middleware(Answer())
        observer.outer_middleware(Person())
        observer.outer_middleware(Gate())
    dp.message.middleware(FreshStep())
    dp.message.middleware(Tidy())
    dp.callback_query.middleware(FreshStep())
    dp.include_router(build_router())
    for layer in (Pace(), Answer()):
        telegram_groups.router.callback_query.outer_middleware(layer)
    return dp


async def _by_place(handler, event, data):
    """الخاص يمشي بكل طبقاته. الكروبات والبطاقات المشاركة إلها راوتر وحده بدون تسجيل. والقنوات تنترك."""
    pressed = isinstance(event, CallbackQuery)
    if not pressed:
        if event.pinned_message and event.from_user and event.from_user.id == event.bot.id:
            with contextlib.suppress(TelegramAPIError):  # «البوت ثبت رسالة»: سطر زايد بالمحادثة
                await event.delete()
            return None
        quiet.saw(event)
    message = event.message if pressed else event
    if message and message.chat.type == "private":
        return await handler(event, data) if event.from_user and not event.from_user.is_bot else None
    if (pressed and event.inline_message_id) or (message and message.chat.type in chats.GROUPS):
        return await telegram_groups.router.propagate_event("callback_query" if pressed else "message", event, **data)
    return None


async def reach_telegram(bot: Bot) -> None:
    """ينتظر النت إذا مقطوع وقت التشغيل، ويگول بوضوح إذا التوكن غلط."""
    wait = 2
    while True:
        try:
            await bot.me()
            return
        except TelegramUnauthorizedError:
            raise SystemExit(f"❌ توكن البوت غلط أو انلغى. خذ الجديد من @BotFather وشغّل: {vault.how()}") from None
        except (TelegramNetworkError, TelegramServerError) as error:
            log.warning("ما وصلت لتليگرام، أحاول بعد %s ثانية: %s", wait, error)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60)


async def main() -> None:
    setup_logs()
    await open_data()
    bot, dp = build_bot(), build_dispatcher()
    clock_work = asyncio.create_task(scheduler.run(bot))
    try:
        await reach_telegram(bot)
        await chats.prepare(bot)
        await commands.for_everyone(bot)
        await broadcaster.resume(bot)
        if waiting := store.get("restart_by"):
            store.set(restart_by=None)
            await notify(bot, waiting, "✅ رجع البوت يشتغل.")
        updates.resume(bot)
        broadcaster.in_background(channel.tell_updates(bot))
        log.info("البوت يشتغل. البيانات بـ %s", config.data_dir)
        await dp.start_polling(bot, allowed_updates=UPDATES, tasks_concurrency_limit=AT_ONCE)
    finally:
        clock_work.cancel()
        await bot.session.close()
        await db.close()
    if store.get("restart_by"):
        # يعيد تشغيل نفسه بنفسه، حتى لو ماكو systemd
        os.execv(sys.executable, [sys.executable, *sys.argv])  # noqa: S606


async def restore_file(source: Path) -> None:
    """python main.py restore FILE: للنسخة الأكبر من 20 MB، أو إذا البوت ما يشتغل."""
    await open_data()
    try:
        with tempfile.TemporaryDirectory() as temp:
            summary = backup.unpack(source, Path(temp))
            safety = await backup.restore(Path(temp))
        print(f"✅ رجعت: {', '.join(summary['files'])}\nنسخة اللي چان قبلها: {safety}")
    except (backup.BadBackup, OSError) as error:
        raise SystemExit(f"❌ {error}") from None
    finally:
        await db.close()


def run() -> None:
    if sys.argv[1:2] == ["restore"] and len(sys.argv) == 3:
        asyncio.run(restore_file(Path(sys.argv[2])))
        return
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
