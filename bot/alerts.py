"""تنبيهات المؤسس: خطأ أو قناة خربانة توصله، بس مو كل دقيقة."""

import time

from aiogram import Bot

from bot.config import config
from bot.ui import notify

_last: dict[str, float] = {}


AI_DOWN = "⚠️ المساعد الذكي ما يجاوب. شوف السجل، وتأكد من المفتاح والرصيد بحساب Mistral."


async def tell_founder(bot: Bot, key: str, text: str, every: int = 3600) -> None:
    now = time.monotonic()
    if key in _last and now - _last[key] < every:
        return
    if len(_last) > 500:
        _last.clear()
    _last[key] = now
    await notify(bot, config.founder_id, text)
