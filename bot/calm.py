"""تليگرام گال «على كيفكم» (429)؟ ننتظر اللي طلبه ونعيد، بدل ما الطالب يشوف رسالة خطأ وقت الزحمة."""

import asyncio
import logging
import random

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramRetryAfter

log = logging.getLogger(__name__)

PATIENCE = 15  # ثواني. انتظار أطول من هذا يقرره اللي طلب (الإذاعة تنتظر، وبطاقة الكروب تتأجل)
TRIES = 3


class Calm(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        for attempt in range(1, TRIES + 1):
            try:
                return await make_request(bot, method)
            except TelegramRetryAfter as wait:
                if attempt == TRIES or wait.retry_after > PATIENCE:
                    raise
                log.warning("تليگرام طلب ننتظر %s ثانية (%s)", wait.retry_after, type(method).__name__)
                await asyncio.sleep(wait.retry_after + random.random())  # مو كلهم يرجعون بنفس اللحظة
        return None
