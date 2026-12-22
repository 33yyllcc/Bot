"""الاشتراك الإجباري. النتيجة تنحفظ كم دقيقة، والقناة الخربانة ما تسد البوت على الناس."""

import logging
import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMemberRestricted

from bot.alerts import tell_founder
from bot.database import db
from bot.ui import esc

log = logging.getLogger(__name__)

KEEP = 5 * 60
_IN = {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
_good_until: dict[int, float] = {}


def reset() -> None:
    _good_until.clear()


async def channels() -> list:
    return await db.all("SELECT * FROM channels ORDER BY rowid")


async def missing(bot: Bot, user_id: int, fresh: bool = False) -> list:
    """القنوات اللي الطالب مو مشترك بيها."""
    now = time.monotonic()
    if not fresh and _good_until.get(user_id, 0) > now:
        return []
    left = []
    for channel in await channels():
        try:
            member = await bot.get_chat_member(channel["channel_id"], user_id)
        except TelegramAPIError as error:
            # البوت مو أدمن، أو انقطاع شبكة: الطالب ما ذنبه
            log.warning("فحص القناة %s ما نجح: %s", channel["channel_id"], error)
            await tell_founder(
                bot, f"channel:{channel['channel_id']}",
                f"⚠️ ما گدرت أفحص الاشتراك بالقناة <code>{esc(channel['channel_id'])}</code>.\n"
                "تأكد إن البوت أدمن بيها. لحد ما تنحل، الطلاب يدخلون بدونها.", every=6 * 3600)
            continue
        inside = member.status in _IN or (isinstance(member, ChatMemberRestricted) and member.is_member)
        if not inside:
            left.append(channel)
    if left:
        _good_until.pop(user_id, None)
    else:
        if len(_good_until) > 20_000:
            _good_until.clear()
        _good_until[user_id] = now + KEEP
    return left
