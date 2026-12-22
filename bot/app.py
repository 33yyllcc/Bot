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
from aiogram.exceptions import TelegramNetworkError, TelegramServerError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import SimpleEventIsolation

from bot import backup, broadcaster, commands, scheduler, updates, vault
from bot.config import config
from bot.database import db
from bot.handlers import build_router
from bot.middlewares import Answer, FreshStep, Gate, Pace, Person, Tidy
from bot.migrate import migrate, needs_upgrade
from bot.storage import SQLiteStorage
from bot.store import store
from bot.ui import notify

log = logging.getLogger(__name__)

# العضوية: حتى نعرف أول ما طالب يشترك بقناة، أو يحظر البوت
UPDATES = ["message", "callback_query", "chat_member", "my_chat_member"]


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
    return Bot(config.bot_token,
               default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True), **extra)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=SQLiteStorage(), events_isolation=SimpleEventIsolation())
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(_private_only)
        observer.outer_middleware(Pace())
        if observer is dp.callback_query:
            observer.outer_middleware(Answer())
        observer.outer_middleware(Person())
        observer.outer_middleware(Gate())
    dp.message.middleware(FreshStep())
    dp.message.middleware(Tidy())
    dp.callback_query.middleware(FreshStep())
    dp.include_router(build_router())
    return dp


async def _private_only(handler, event, data):
    """البوت يشتغل بالخاص بس، مو بالگروبات."""
    chat = event.chat if hasattr(event, "chat") else event.message and event.message.chat
    if chat and chat.type == "private" and event.from_user and not event.from_user.is_bot:
        return await handler(event, data)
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
        await commands.for_everyone(bot)
        await broadcaster.resume(bot)
        if waiting := store.get("restart_by"):
            store.set(restart_by=None)
            await notify(bot, waiting, "✅ رجع البوت يشتغل.")
        updates.resume(bot)
        log.info("البوت يشتغل. البيانات بـ %s", config.data_dir)
        await dp.start_polling(bot, allowed_updates=UPDATES)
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
