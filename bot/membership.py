"""الاشتراك الإجباري.

- النتيجة تنحفظ كم دقيقة، فالطالب المشترك ما ينفحص بكل ضغطة.
- القناة اللي ما تنفحص (البوت مو أدمن بيها) ما تسد البوت على الناس، والمؤسس يوصله خبر.
- تليگرام يخبر البوت أول ما واحد يدخل القناة أو يطلع منها (لازم البوت أدمن بيها)، فاللي اشترك يدخل وحده
  بدون ما يضغط «تم الاشتراك»، واللي طلع ينطلب منه يرجع بأول ضغطة.
- العد: الطالب اللي انطلب منه يشترك بقناة واشترك بيها ينحسب مرة وحدة (حتى لو طلع ورجع).
- التمويل: قناة إلها عدد (goal). أول ما يوصل عدد اللي اشتركوا بيها من البوت، تنشال وحدها من الاشتراك.
"""

import asyncio
import logging
import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import Chat, ChatMember, ChatMemberRestricted

from bot import clock
from bot.alerts import tell_founder
from bot.config import config
from bot.database import db
from bot.ui import bar, btn, count, esc, kb, notify

log = logging.getLogger(__name__)

KEEP = 10 * 60
SCREEN_LIFE = 3600  # شاشة «اشترك» تبقى حية ساعة: إذا اشترك خلالها ندخله وحدنا
_IN = {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
_good_until: dict[int, float] = {}
_screens: dict[int, tuple[int, float]] = {}  # الطالب ← (رسالة شاشة الاشتراك، وقتها)


def reset() -> None:
    _good_until.clear()
    _screens.clear()


async def channels() -> list:
    return await db.all("SELECT * FROM channels ORDER BY rowid")


async def permanent() -> list:
    """قنوات الاشتراك الدائم (بدون الممولة)."""
    return [row for row in await channels() if not row["goal"]]


def inside(member: ChatMember) -> bool:
    return member.status in _IN or (isinstance(member, ChatMemberRestricted) and member.is_member)


async def channel_of(chat: Chat):
    """سطر القناة إذا هي من قنوات الاشتراك (محفوظة برقمها أو بمعرفها)."""
    names = {str(chat.id)} | ({f"@{chat.username.lower()}"} if chat.username else set())
    return next((row for row in await channels() if str(row["channel_id"]).lower() in names), None)


async def _check(bot: Bot, channel, user_id: int) -> bool | None:
    """True مشترك، False مو مشترك، None ما انفحصت (والطالب ما ذنبه)."""
    try:
        return inside(await bot.get_chat_member(channel["channel_id"], user_id))
    except (TelegramNetworkError, TelegramServerError, TelegramRetryAfter) as error:
        log.warning("فحص القناة %s تأخر: %s", channel["channel_id"], error)  # عطل مؤقت من الشبكة أو تليگرام
    except TelegramAPIError as error:
        log.warning("فحص القناة %s ما نجح: %s", channel["channel_id"], error)
        await tell_founder(
            bot, f"channel:{channel['channel_id']}",
            f"⚠️ ما گدرت أفحص الاشتراك بقناة <b>{esc(channel['title'] or channel['channel_id'])}</b>.\n"
            "تأكد إن البوت أدمن بيها. لحد ما تنحل، الطلاب يدخلون بدونها.\n\n"
            "تشوف حالة كل القنوات من: ⚙️ الإعدادات ← 📢 القنوات", every=6 * 3600)
    return None


async def missing(bot: Bot, user_id: int, fresh: bool = False) -> list:
    """القنوات اللي الطالب مو مشترك بيها."""
    now = time.monotonic()
    if not fresh and _good_until.get(user_id, 0) > now:
        return []
    rows = await channels()
    states = await asyncio.gather(*(_check(bot, channel, user_id) for channel in rows))
    left = [channel for channel, state in zip(rows, states, strict=True) if state is False]
    here = {channel["channel_id"]: channel for channel, state in zip(rows, states, strict=True) if state}
    if here:  # اشترك بقناة انطلبت منه: تنحسب إله
        for row in await db.all("SELECT channel_id FROM channel_joins WHERE user_id = ? AND joined = 0", user_id):
            if row["channel_id"] in here:
                await joined(bot, here[row["channel_id"]], user_id)
    if left:
        _good_until.pop(user_id, None)
    else:
        if len(_good_until) > 20_000:
            _good_until.clear()
        _good_until[user_id] = now + KEEP
        _screens.pop(user_id, None)
    return left


def shown(user_id: int, message_id: int | None) -> None:
    """شاشة «اشترك» انعرضت للطالب: نتذكرها حتى نبدلها أول ما يشترك."""
    if message_id:
        if len(_screens) > 20_000:
            _screens.clear()
        _screens[user_id] = (message_id, time.monotonic())


def screen_of(user_id: int) -> int | None:
    message_id, at = _screens.get(user_id, (None, 0))
    return message_id if message_id and time.monotonic() - at < SCREEN_LIFE else None


def left_channel(user_id: int) -> None:
    """طلع من قناة: ينفحص من جديد بأول ضغطة."""
    _good_until.pop(user_id, None)


async def asked(user_id: int, rows: list) -> None:
    """شاشة «اشترك» طلبت منه هالقنوات: نتذكرها حتى نحسبه إذا اشترك."""
    for channel in rows:
        await db.run("INSERT OR IGNORE INTO channel_joins (channel_id, user_id, joined) VALUES (?, ?, 0)",
                     channel["channel_id"], user_id)


async def joined(bot: Bot, channel, user_id: int) -> None:
    """واحد دخل القناة. ينحسب إذا البوت هو اللي طلبها منه، ومرة وحدة بس. وإذا القناة ممولة ووصل عددها، توگف."""
    flipped = await db.run("UPDATE channel_joins SET joined = 1 WHERE channel_id = ? AND user_id = ? AND joined = 0",
                           channel["channel_id"], user_id)
    if not flipped.rows:
        return
    await db.run("UPDATE channels SET joined = COALESCE(joined, 0) + 1 WHERE channel_id = ?", channel["channel_id"])
    row = await db.one("SELECT * FROM channels WHERE channel_id = ?", channel["channel_id"])
    if row and row["goal"] and row["joined"] >= row["goal"]:
        await finish_promo(bot, row, "done")


# ---------------------------------------------------------------- التمويل

async def promos() -> list:
    return await db.all("SELECT rowid AS n, * FROM channels WHERE goal > 0 ORDER BY rowid")


def promo_line(row) -> str:
    done = min(row["joined"] or 0, row["goal"])
    return f"{bar(done, row['goal'])} <b>{done:,}</b> من {row['goal']:,} ({done * 100 // row['goal']}%)"


def took(seconds: int) -> str:
    minutes = max(seconds // 60, 1)
    if minutes < 60:
        return count(minutes, "minute")
    return count(minutes // 60, "hour") if minutes < 2880 else count(minutes // 1440, "day")


async def start_promo(channel_id: str, url: str, title: str, goal: int, by_id: int) -> None:
    await db.run("DELETE FROM channel_joins WHERE channel_id = ?", channel_id)  # عد جديد من الصفر
    await db.run(
        """INSERT INTO channels (channel_id, url, title, joined, goal, started_at, by_id) VALUES (?, ?, ?, 0, ?, ?, ?)""",
        channel_id, url, title, goal, clock.epoch(), by_id)
    _good_until.clear()  # الكل ينفحص من جديد


async def finish_promo(bot: Bot, row, reason: str) -> bool:
    """يوگف التمويل: القناة تنشال من الاشتراك، وينحفظ شنو صار، ويوصل خبر للمؤسس واللي بداه."""
    gone = await db.run("DELETE FROM channels WHERE channel_id = ? AND goal > 0", row["channel_id"])
    if not gone.rows:
        return False  # توگف قبل لحظة من مكان ثاني
    now = clock.epoch()
    await db.run(
        """INSERT INTO promos (channel_id, title, url, goal, joined, started_at, ended_at, by_id, reason)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", row["channel_id"], row["title"], row["url"], row["goal"],
        row["joined"] or 0, row["started_at"], now, row["by_id"], reason)
    await db.run("DELETE FROM channel_joins WHERE channel_id = ?", row["channel_id"])
    title = esc(row["title"] or row["channel_id"])
    head = f"🎉 <b>خلص تمويل {title}!</b>" if reason == "done" else f"⏹ <b>توگف تمويل {title}</b>"
    text = (f"{head}\n\n👥 اشتركوا بيها من البوت: <b>{row['joined'] or 0:,}</b> من {row['goal']:,}\n"
            f"⏱ المدة: {took(now - (row['started_at'] or now))}\n\n"
            "القناة انشالت من الاشتراك الإجباري، والطلاب يدخلون بدونها.")
    for user_id in dict.fromkeys((config.founder_id, row["by_id"])):
        if user_id:
            await notify(bot, user_id, text, kb(btn("💰 التمويل", "promo_menu")),
                         effect="party" if reason == "done" else None)
    return True


async def health(bot: Bot, rows: list | None = None) -> list[dict]:
    """حالة كل قناة هسه: البوت أدمن بيها؟ وكم مشترك؟"""
    async def one(channel) -> dict:
        state = {"row": channel, "ok": False, "members": None}
        try:
            me = await bot.get_chat_member(channel["channel_id"], bot.id)
            state["ok"] = me.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
            state["members"] = await bot.get_chat_member_count(channel["channel_id"])
        except TelegramAPIError as error:
            log.info("حالة القناة %s: %s", channel["channel_id"], error)
        return state

    return list(await asyncio.gather(*(one(channel) for channel in (await channels() if rows is None else rows))))
