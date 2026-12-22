"""الاشتراك الإجباري.

- النتيجة تنحفظ كم دقيقة، فالطالب المشترك ما ينفحص بكل ضغطة.
- القناة اللي ما تنفحص (البوت مو أدمن بيها) ما تسد البوت على الناس، والمؤسس يوصله خبر.
- تليگرام يخبر البوت أول ما واحد يدخل القناة أو يطلع منها (لازم البوت أدمن بيها)، فاللي اشترك يدخل وحده
  بدون ما يضغط «تم الاشتراك»، واللي طلع ينطلب منه يرجع بأول ضغطة.
"""

import asyncio
import logging
import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import Chat, ChatMember, ChatMemberRestricted

from bot.alerts import tell_founder
from bot.database import db
from bot.ui import esc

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


async def count_join(channel) -> None:
    """واحد اشترك بالقناة من شاشة البوت."""
    await db.run("UPDATE channels SET joined = COALESCE(joined, 0) + 1 WHERE channel_id = ?", channel["channel_id"])


async def health(bot: Bot) -> list[dict]:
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

    return list(await asyncio.gather(*(one(channel) for channel in await channels())))
