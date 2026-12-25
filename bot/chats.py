"""كروبات تليگرام اللي البوت بيها: إعداداتها ومنو أدمنيتها.

الأدمنية ينسألون من تليگرام نفسه (getChatAdministrators)، والجواب ينحفظ كم دقيقة حتى ما نسأل بكل ضغطة.
"""

import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat

from bot import clock
from bot.database import db
from bot.store import store

log = logging.getLogger(__name__)

KEEP = 5 * 60
ASK_AGAIN = 20  # واحد مو بالقائمة المحفوظة (يمكن صار أدمن هسه): نسأل من جديد، بس مو بكل ضغطة
GROUPS = ("group", "supergroup")
_admins: dict[int, tuple[float, frozenset[int]]] = {}
_titles: dict[int, str] = {}
_closed: dict[int, tuple[float, bool]] = {}


def forget() -> None:
    _admins.clear()
    _titles.clear()
    _closed.clear()


# اللي تحتاجه الكروبات من إعدادات البوت نفسه. البوت يشغلهن وحده (setMySettings)، بدون BotFather
DOORS = {
    "can_join_groups": "ينضاف للكروبات",
    "can_read_all_group_messages": "يقرا «سشن دراسي» من الكروب",
    "supports_inline_queries": "بطاقة السشن تنشارك بأي كروب",
}


async def ready(bot: Bot) -> dict[str, bool]:
    """حالة كل إعداد هسه، من تليگرام نفسه."""
    bot._me = me = await bot.get_me()
    return {name: bool(getattr(me, name, False)) for name in DOORS}


async def prepare(bot: Bot) -> dict[str, bool]:
    """يشغل الناقص منهن. إذا تليگرام ما قبل، تبقى شاشة المالك تگول شنو يسوي بإيده."""
    state = await ready(bot)
    if all(state.values()) and store.get("inline_feedback"):
        return state
    try:
        await bot.set_my_settings(**{name: True for name, on in state.items() if not on},
                                  inline_query_placeholder="اختار السشن…", inline_feedback_share_denominator=1)
    except TelegramAPIError as error:
        log.warning("إعدادات الكروبات ما اشتغلت وحدها: %s", error)
        return state
    store.set(inline_feedback=True)
    return await ready(bot)


async def get(chat_id: int):
    return await db.one("SELECT * FROM chats WHERE chat_id = ?", chat_id)


async def remember(chat: Chat, by: int | None = None) -> None:
    """الكروب معروف واسمه محدّث. ما تكتب شي إذا ماكو جديد."""
    title = (chat.title or "كروب")[:120]
    if _titles.get(chat.id) == title and by is None:
        return
    await db.run(
        """INSERT INTO chats (chat_id, title, added_by, added_at) VALUES (?, ?, ?, ?)
           ON CONFLICT(chat_id) DO UPDATE SET title = excluded.title, active = 1,
               added_by = COALESCE(excluded.added_by, added_by)""", chat.id, title, by, clock.epoch())
    _titles[chat.id] = title


async def gone(chat_id: int) -> None:
    """البوت طلع من الكروب."""
    _titles.pop(chat_id, None)
    _admins.pop(chat_id, None)
    await db.run("UPDATE chats SET active = 0 WHERE chat_id = ?", chat_id)


async def moved(old_id: int, new_id: int) -> None:
    """الكروب كبر وصار سوبر كروب: رقمه يتغير، وسشناته تبقى إله."""
    forget()
    async with db.tx():
        if await get(new_id):
            await db.run("DELETE FROM chats WHERE chat_id = ?", old_id)
        else:
            await db.run("UPDATE chats SET chat_id = ? WHERE chat_id = ?", new_id, old_id)
        await db.run("UPDATE rooms SET chat_id = ? WHERE chat_id = ?", new_id, old_id)
        await db.run("DELETE FROM room_cards WHERE chat_id = ?", old_id)
        await db.run("UPDATE contests SET chat_id = ? WHERE chat_id = ?", new_id, old_id)


async def saw_channel(chat_id: int, title: str | None) -> None:
    """البوت أدمن بهالقناة: تطلع جاهزة بالاختيار (قناة البوت، العد التنازلي)."""
    await db.run("""INSERT INTO bot_channels (chat_id, title) VALUES (?, ?)
                    ON CONFLICT(chat_id) DO UPDATE SET title = excluded.title""", chat_id, (title or "قناة")[:120])


async def channels() -> list[dict]:
    """القنوات اللي نعرف البوت بيها: اللي صار أدمن بيها، وقنوات الاشتراك."""
    found = {row["chat_id"]: row["title"] for row in await db.all("SELECT * FROM bot_channels ORDER BY title")}
    for row in await db.all("SELECT channel_id, title FROM channels ORDER BY rowid"):
        if str(row["channel_id"]).lstrip("-").isdigit():
            found.setdefault(int(row["channel_id"]), row["title"] or "قناة")
    return [{"chat_id": chat_id, "title": title} for chat_id, title in found.items()]


async def outlets() -> list[dict]:
    """كل مكان يگدر البوت يكتب بيه: القنوات أول، وبعدها الكروبات."""
    groups = await db.all("SELECT chat_id, title FROM chats WHERE active = 1 ORDER BY title, chat_id")
    return ([{"id": row["chat_id"], "title": row["title"], "channel": True} for row in await channels()]
            + [{"id": row["chat_id"], "title": row["title"], "channel": False} for row in groups])


async def _ask(bot: Bot, chat_id: int) -> frozenset[int]:
    try:
        found = frozenset(member.user.id for member in await bot.get_chat_administrators(chat_id))
    except TelegramAPIError as error:
        log.warning("أدمنية الكروب %s: %s", chat_id, error)
        found = _admins.get(chat_id, (0.0, frozenset()))[1]
    if len(_admins) > 5000:
        _admins.clear()
    _admins[chat_id] = (time.monotonic(), found)
    return found


async def closed(bot: Bot, chat_id: int) -> bool:
    """الأدمنية غالقين الدردشة على الأعضاء. تليگرام ما يخبرنا من تتغير، فنسأله (مو أكثر من مرة كل 20 ثانية)."""
    at, shut = _closed.get(chat_id, (float("-inf"), False))
    if time.monotonic() - at < ASK_AGAIN:
        return shut
    try:
        allowed = (await bot.get_chat(chat_id)).permissions
        shut = bool(allowed) and allowed.can_send_messages is False
    except TelegramAPIError as error:
        log.warning("صلاحيات الكروب %s: %s", chat_id, error)
    if len(_closed) > 5000:
        _closed.clear()
    _closed[chat_id] = (time.monotonic(), shut)
    return shut


async def is_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    at, known = _admins.get(chat_id, (float("-inf"), frozenset()))
    age = time.monotonic() - at
    if age < KEEP and user_id in known:
        return True
    if age < ASK_AGAIN:
        return False
    return user_id in await _ask(bot, chat_id)
