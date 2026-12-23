"""نتيجة ثقيلة (توب، ترتيب) تنحفظ دقيقة: ألف واحد يفتحونها سوا، والداتابيس تنسأل مرة وحدة."""

import asyncio
import time

SECONDS = 60
_kept: dict[str, tuple[float, object]] = {}
_making: dict[str, asyncio.Task] = {}


def forget() -> None:
    _kept.clear()
    _making.clear()


async def kept(key: str, make, seconds: int = SECONDS):
    """make: دالة بدون مدخلات ترجع awaitable. اللي يجون وهي بعدها تنحسب ينتظرون نفس الحساب."""
    old = _kept.get(key)
    if old and time.monotonic() - old[0] < seconds:
        return old[1]
    if not (task := _making.get(key)):
        task = _making[key] = asyncio.ensure_future(_make(key, make))
    return await asyncio.shield(task)


async def _make(key: str, make):
    try:
        value = await make()
        if len(_kept) > 2000:
            _kept.clear()
        _kept[key] = (time.monotonic(), value)
        return value
    finally:
        _making.pop(key, None)
