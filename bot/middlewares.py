"""الطبقات اللي تمر بيها كل رسالة وكل ضغطة قبل ما توصل لأي قسم."""

import contextlib
import logging
import time
from collections import deque

from aiogram import BaseMiddleware
from aiogram.dispatcher.flags import get_flag
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from bot import membership, paused, people, points, screens
from bot.ui import _answered, notify, toast

log = logging.getLogger(__name__)


class Pace(BaseMiddleware):
    """اللي يضغط بجنون (أكثر من 20 مرة بـ 10 ثواني) ينطلب منه يهدي، والباقي ما يتأثر.

    الكادر يگدر يدز ملفاته كلها سوا: رسائلهم ما تنعد.
    """

    LIMIT, SPAN = 20, 10

    def __init__(self) -> None:
        self._seen: dict[int, deque] = {}

    async def __call__(self, handler, event, data):
        now = time.monotonic()
        if len(self._seen) > 10_000:
            self._seen = {key: times for key, times in self._seen.items() if times and now - times[-1] < self.SPAN}
        times = self._seen.setdefault(event.from_user.id, deque())
        while times and now - times[0] > self.SPAN:
            times.popleft()
        if len(times) >= self.LIMIT and not (isinstance(event, Message) and await people.role_of(event.from_user.id)):
            if isinstance(event, CallbackQuery):
                await toast(event, "على كيفك 🙂 ثواني وارجع اضغط")
            return None
        times.append(now)
        return await handler(event, data)


class Answer(BaseMiddleware):
    """كل ضغطة زر تنجاوب، فالزر ما يبقى يفتر عند الطالب."""

    async def __call__(self, handler, event, data):
        token = _answered.set([])
        try:
            return await handler(event, data)
        finally:
            try:
                await toast(event)
            finally:
                _answered.reset(token)


class Person(BaseMiddleware):
    """يجيب المستخدم ورتبته، ويحسب ستريك اليوم."""

    async def __call__(self, handler, event, data):
        user = await people.touch(event.from_user)
        if user["banned"]:
            text = "🚫 حسابك موقوف من الإدارة."
            if isinstance(event, CallbackQuery):
                await toast(event, text, alert=True)
            elif (event.text or "").startswith("/start"):
                await notify(data["bot"], event.from_user.id, text)
            return None
        badges: list[str] = []
        if user["is_registered"]:
            user, badges = await people.check_in(user)
        data["user"], data["role"] = user, await people.role_of(event.from_user.id)
        result = await handler(event, data)
        if badges:
            await points.celebrate(data["bot"], event.from_user.id, *badges)
        return result


class Gate(BaseMiddleware):
    """قبل أي قسم: تسجيل، وبعده الاشتراك بالقنوات. الكادر يعبر."""

    async def __call__(self, handler, event, data):
        user = data["user"]
        if data["role"] or self._open(event, data.get("raw_state")):
            return await handler(event, data)
        if not user["is_registered"] and not self._inside_room(event, data.get("raw_state")):
            return await screens.welcome(event, user)
        missing = await membership.missing(data["bot"], user["user_id"])
        if missing:
            if isinstance(event, CallbackQuery) and (event.data or "").startswith("rp_in_"):
                await people.remember_link(user["user_id"], f"s_{event.data[6:]}")  # يدخل السشن أول ما يشترك
            return await screens.join(event, missing)
        return await handler(event, data)

    @staticmethod
    def _inside_room(event, state: str | None) -> bool:
        """جاي من كروب وبعده ما سجل: شاشة السشن تشتغل عنده، والباقي بعد التسجيل."""
        return (event.data or "").startswith("rp_") if isinstance(event, CallbackQuery) else state == "Room:goal"

    @staticmethod
    def _open(event, state: str | None) -> bool:
        if isinstance(event, Message):
            return (event.text or "").startswith("/start") or (state or "").startswith("Register:")
        return (event.data or "") in ("start_journey", "verify_final") or (event.data or "").startswith("reg_")


class Tidy(BaseMiddleware):
    """السؤال اللي انجاوب بكتابة تنشال أزراره (زر الإلغاء)، فما تبقى أزرار ميتة بالمحادثة."""

    async def __call__(self, handler, event, data):
        before = data.get("raw_state")
        prompt = (await data["state"].get_data()).get("prompt") if before else None
        result = await handler(event, data)
        if prompt and await data["state"].get_state() != before:
            with contextlib.suppress(TelegramAPIError):
                await data["bot"].edit_message_reply_markup(chat_id=event.chat.id, message_id=prompt, reply_markup=None)
        return result


class FreshStep(BaseMiddleware):
    """أي زر أو أمر يلغي الكتابة اللي چان البوت ينتظرها (إلا المعلّم keep)، والامتحان يتعلّق وما يضيع."""

    async def __call__(self, handler, event, data):
        moves = isinstance(event, CallbackQuery) or (event.text or "").startswith("/")
        if moves and data.get("raw_state") and not get_flag(data, "keep"):
            if data["raw_state"] == paused.EXAM_STATE:
                await paused.save(event.from_user.id, await data["state"].get_data())
            await data["state"].clear()
        return await handler(event, data)
