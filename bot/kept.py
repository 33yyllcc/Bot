"""نتيجة ثقيلة (توب، ترتيب) تنحفظ دقيقة: ألف واحد يفتحونها سوا، والداتابيس تنسأل مرة وحدة."""

import time

SECONDS = 60
_kept: dict[str, tuple[float, object]] = {}


def forget() -> None:
    _kept.clear()


async def kept(key: str, make):
    """make: دالة بدون مدخلات ترجع awaitable."""
    old = _kept.get(key)
    if old and time.monotonic() - old[0] < SECONDS:
        return old[1]
    value = await make()
    if len(_kept) > 2000:
        _kept.clear()
    _kept[key] = (time.monotonic(), value)
    return value
