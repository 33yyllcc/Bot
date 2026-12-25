"""حتى البوت ما يسوي هوسة بالكروبات.

- يعرف آخر رسالة بكل كروب، فبطاقة السشن تنزل من جديد بس إذا انغطت بسوالفهم.
- الردود الصغيرة (رفض، تأكيد) تنمسح وحدها بعد دقيقة، وسؤال «أي مادة؟» بعد 5 دقايق.
- من التوب تبقى وحدة بس: الأحدث.

كله بالذاكرة: ماكو كتابة بالقاعدة مع كل رسالة تنكتب بالكروب.
"""

import contextlib

from aiogram import Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from bot import chats, clock
from bot.broadcaster import in_background, turn

NOTE, QUESTION = 60, 5 * 60  # ثواني
MOST = 50_000  # كروب ومحادثة نتذكر آخر رسالتها
_last: dict[tuple[int, int | None], int] = {}
_notes: list[tuple[int, int, int]] = []  # (شوكت تنمسح، الكروب، الرسالة)
_only: dict[tuple[int, str], int] = {}


def forget() -> None:
    for kept in (_last, _notes, _only):
        kept.clear()


def saw(message: Message) -> None:
    """رسالة جديدة بالكروب، من أي واحد أو من البوت نفسه."""
    if message.chat.type not in chats.GROUPS:
        return
    if len(_last) > MOST:
        _last.clear()
    place = message.chat.id, message.message_thread_id if message.is_topic_message else None
    _last[place] = max(_last.get(place, 0), message.message_id)


def is_last(chat_id: int, thread_id: int | None, message_id: int) -> bool:
    """ما نعرف (البوت توه اشتغل)؟ نعتبرها انغطت."""
    return _last.get((chat_id, thread_id)) == message_id


class Seen(BaseRequestMiddleware):
    """يسجل الرسايل اللي يدزها البوت."""

    async def __call__(self, make_request, bot, method):
        sent = await make_request(bot, method)
        if isinstance(sent, Message):
            saw(sent)
        return sent


def fades(message: Message, seconds: int = NOTE) -> None:
    """رسالة شغلها مؤقت: تنمسح وحدها."""
    _notes.append((clock.epoch() + seconds, message.chat.id, message.message_id))


async def note(message: Message, text: str, markup=None, seconds: int = NOTE) -> None:
    """رد صغير بالكروب، وينمسح وحده."""
    fades(await message.reply(text, reply_markup=markup), seconds)


async def only(bot: Bot, kind: str, message: Message) -> None:
    """من هالنوع تبقى رسالة وحدة بالكروب: هاي."""
    old = _only.get((message.chat.id, kind))
    _only[message.chat.id, kind] = message.message_id
    if old:
        await _delete(bot, message.chat.id, old)


async def tick(bot: Bot) -> None:
    now = clock.epoch()
    due = [one for one in _notes if one[0] <= now]
    if due:
        _notes[:] = [one for one in _notes if one[0] > now]
        in_background(_sweep(bot, due))


async def _sweep(bot: Bot, due: list[tuple[int, int, int]]) -> None:
    for _, chat_id, message_id in due:
        await _delete(bot, chat_id, message_id)


async def _delete(bot: Bot, chat_id: int, message_id: int) -> None:
    with contextlib.suppress(TelegramAPIError):  # يمكن أدمن مسحها قبلنا
        await turn()
        await bot.delete_message(chat_id, message_id)
